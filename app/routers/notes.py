import secrets
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app import moderation
from app.config import get_settings
from app.deps import AdminUser, CurrentUser, DbSession
from app.models import ModerationStatus, Note, Role, User
from app.pagination import PageQuery, page_out, paginate
from app.schemas import DownloadLinkOut, NoteOut, NoteUpdate, PageOut, RejectIn
from app.security import create_download_token, decode_token
from app.uploads import UploadValidationError, validate_upload_content

router = APIRouter(prefix="/notes", tags=["notes"])

# Only document/image types students actually share. The stored file always
# gets one of these extensions, never the one from the client.
ALLOWED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
# Served inline in the browser; everything else downloads as an attachment.
INLINE_TYPES = {"application/pdf", "image/png", "image/jpeg", "text/plain"}
CHUNK_SIZE = 1024 * 1024


def _note_query():
    return select(Note).options(joinedload(Note.uploader))


def _get_note(db: DbSession, note_id: int) -> Note:
    note = db.scalar(_note_query().where(Note.id == note_id))
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Note not found")
    return note


def _can_view(note: Note, user: User) -> bool:
    return note.status == ModerationStatus.approved or note.uploader_id == user.id or user.role == Role.admin


def _get_visible_note(db: DbSession, note_id: int, user: User) -> Note:
    note = _get_note(db, note_id)
    if not _can_view(note, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Note not found")
    return note


def _file_path(note: Note) -> Path:
    return get_settings().upload_path / note.stored_name


def _safe_display_name(name: str) -> str:
    cleaned = Path(name.replace("\\", "/")).name.strip()
    cleaned = "".join(ch for ch in cleaned if ch.isprintable() and ch not in '"<>|:*?')
    return cleaned[:255] or "file"


# ---------- Student endpoints ----------


@router.get("", response_model=PageOut[NoteOut])
def list_notes(
    user: CurrentUser,
    db: DbSession,
    page: PageQuery,
    q: Annotated[str | None, Query(max_length=100)] = None,
    course: Annotated[str | None, Query(max_length=50)] = None,
) -> PageOut[NoteOut]:
    """Approved notes, newest first, paginated with page/page_size."""
    stmt = _note_query().where(Note.status == ModerationStatus.approved)
    if course:
        stmt = stmt.where(Note.course == course.strip().upper())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Note.title.ilike(like), Note.course.ilike(like), Note.description.ilike(like)))
    stmt = stmt.order_by(Note.created_at.desc(), Note.id.desc())
    items, total = paginate(db, stmt, page)
    return page_out(items, total, page)


@router.get("/mine", response_model=PageOut[NoteOut])
def my_notes(user: CurrentUser, db: DbSession, page: PageQuery) -> PageOut[NoteOut]:
    """Everything the current user uploaded, including pending and rejected."""
    stmt = (
        _note_query()
        .where(Note.uploader_id == user.id)
        .order_by(Note.created_at.desc(), Note.id.desc())
    )
    items, total = paginate(db, stmt, page)
    return page_out(items, total, page)


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
async def upload_note(
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(min_length=1, max_length=200)],
    course: Annotated[str, Form(min_length=1, max_length=50)],
    description: Annotated[str | None, Form(max_length=2000)] = None,
) -> Note:
    settings = get_settings()
    title = title.strip()
    course = course.strip().upper()
    if not title or not course:
        raise HTTPException(422, "Title and course are required")

    display_name = _safe_display_name(file.filename or "")
    extension = Path(display_name).suffix.lower()
    content_type = ALLOWED_TYPES.get(extension)
    if content_type is None:
        allowed = ", ".join(sorted(ALLOWED_TYPES))
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"File type not allowed. Use one of: {allowed}")

    upload_dir = settings.upload_path
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}{extension}"
    destination = upload_dir / stored_name
    max_bytes = settings.max_upload_mb * 1024 * 1024

    # Stream to disk in chunks so a huge upload never sits in memory,
    # and stop as soon as it goes over the limit.
    size = 0
    try:
        with destination.open("wb") as out:
            while chunk := await file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "File is empty")
        try:
            validate_upload_content(destination, extension)
        except UploadValidationError as exc:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    note = Note(
        uploader_id=user.id,
        title=title,
        course=course,
        description=(description or "").strip() or None,
        file_name=display_name,
        stored_name=stored_name,
        file_size=size,
        content_type=content_type,
        # Admin uploads skip the queue.
        status=ModerationStatus.approved if user.role == Role.admin else ModerationStatus.pending,
    )
    if user.role == Role.admin:
        moderation.approve(note, user)
    db.add(note)
    try:
        db.commit()
    except BaseException:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    return _get_note(db, note.id)


@router.get("/{note_id}", response_model=NoteOut)
def get_note(note_id: int, user: CurrentUser, db: DbSession) -> Note:
    return _get_visible_note(db, note_id, user)


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(note_id: int, body: NoteUpdate, user: CurrentUser, db: DbSession) -> Note:
    """Edit metadata of your own note while it is still pending moderation."""
    note = _get_visible_note(db, note_id, user)
    if note.uploader_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only edit your own notes")
    if note.status != ModerationStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only pending notes can be edited")

    changes = body.model_dump(exclude_unset=True)
    cleared = sorted(name for name in ("title", "course") if name in changes and changes[name] is None)
    if cleared:
        raise HTTPException(422, f"These fields can't be null: {', '.join(cleared)}")
    if "course" in changes:
        changes["course"] = changes["course"].upper()
    for name, value in changes.items():
        setattr(note, name, value)
    db.commit()
    return _get_note(db, note_id)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int, user: CurrentUser, db: DbSession) -> Response:
    note = _get_visible_note(db, note_id, user)
    if note.uploader_id != user.id and user.role != Role.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only delete your own notes")
    path = _file_path(note)
    db.delete(note)
    db.commit()
    path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{note_id}/download-link", response_model=DownloadLinkOut)
def create_download_link(note_id: int, request: Request, user: CurrentUser, db: DbSession) -> DownloadLinkOut:
    """Returns a short-lived URL the app can open in a browser or pass to a downloader."""
    note = _get_visible_note(db, note_id, user)
    token = create_download_token(user.id, note.id)
    url = str(request.url_for("download_note_file", note_id=note.id).include_query_params(token=token))
    return DownloadLinkOut(url=url, expires_in_seconds=get_settings().download_token_expire_minutes * 60)


@router.get("/{note_id}/file", name="download_note_file")
def download_note_file(note_id: int, token: Annotated[str, Query()], db: DbSession) -> FileResponse:
    payload = decode_token(token, expected_type="download")
    if payload is None or payload.get("note_id") != note_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Download link is invalid or has expired")

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Download link is invalid or has expired")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Download link is invalid or has expired")
    # Visibility is re-checked so a link stops working if the note is rejected.
    note = _get_visible_note(db, note_id, user)

    path = _file_path(note)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File is missing on the server")

    disposition = "inline" if note.content_type in INLINE_TYPES else "attachment"
    return FileResponse(
        path,
        media_type=note.content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(note.file_name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


# ---------- Admin moderation ----------


@router.get("/admin/queue", response_model=PageOut[NoteOut], tags=["admin"])
def moderation_queue(
    admin: AdminUser,
    db: DbSession,
    page: PageQuery,
    status_filter: Annotated[ModerationStatus, Query(alias="status")] = ModerationStatus.pending,
) -> PageOut[NoteOut]:
    stmt = (
        _note_query()
        .where(Note.status == status_filter)
        .order_by(Note.created_at.asc(), Note.id.asc())
    )
    items, total = paginate(db, stmt, page)
    return page_out(items, total, page)


@router.post("/{note_id}/approve", response_model=NoteOut, tags=["admin"])
def approve_note(note_id: int, admin: AdminUser, db: DbSession) -> Note:
    note = _get_note(db, note_id)
    moderation.approve(note, admin)
    db.commit()
    return _get_note(db, note_id)


@router.post("/{note_id}/reject", response_model=NoteOut, tags=["admin"])
def reject_note(note_id: int, body: RejectIn, admin: AdminUser, db: DbSession) -> Note:
    note = _get_note(db, note_id)
    moderation.reject(note, admin, body.reason)
    db.commit()
    return _get_note(db, note_id)
