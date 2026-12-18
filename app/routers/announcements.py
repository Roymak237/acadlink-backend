from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app import moderation
from app.deps import AdminUser, CurrentUser, DbSession
from app.models import Announcement, ModerationStatus, Priority, Role, User
from app.schemas import AnnouncementIn, AnnouncementOut, RejectIn

router = APIRouter(prefix="/announcements", tags=["announcements"])


def _query():
    return select(Announcement).options(joinedload(Announcement.author))


def _get(db: DbSession, announcement_id: int) -> Announcement:
    item = db.scalar(_query().where(Announcement.id == announcement_id))
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Announcement not found")
    return item


def _get_visible(db: DbSession, announcement_id: int, user: User) -> Announcement:
    item = _get(db, announcement_id)
    if item.status != ModerationStatus.approved and item.author_id != user.id and user.role != Role.admin:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Announcement not found")
    return item


@router.get("", response_model=list[AnnouncementOut])
def list_announcements(
    user: CurrentUser,
    db: DbSession,
    priority: Priority | None = None,
    course: Annotated[str | None, Query(max_length=100)] = None,
) -> list[Announcement]:
    """Approved announcements, newest first."""
    stmt = _query().where(Announcement.status == ModerationStatus.approved)
    if priority:
        stmt = stmt.where(Announcement.priority == priority)
    if course:
        stmt = stmt.where(Announcement.course == course.strip())
    return list(db.scalars(stmt.order_by(Announcement.created_at.desc(), Announcement.id.desc())))


@router.get("/mine", response_model=list[AnnouncementOut])
def my_announcements(user: CurrentUser, db: DbSession) -> list[Announcement]:
    stmt = (
        _query()
        .where(Announcement.author_id == user.id)
        .order_by(Announcement.created_at.desc(), Announcement.id.desc())
    )
    return list(db.scalars(stmt))


@router.post("", response_model=AnnouncementOut, status_code=status.HTTP_201_CREATED)
def create_announcement(body: AnnouncementIn, user: CurrentUser, db: DbSession) -> Announcement:
    item = Announcement(author_id=user.id, **body.model_dump())
    if user.role == Role.admin:
        moderation.approve(item, user)
    db.add(item)
    db.commit()
    return _get(db, item.id)


@router.get("/{announcement_id}", response_model=AnnouncementOut)
def get_announcement(announcement_id: int, user: CurrentUser, db: DbSession) -> Announcement:
    return _get_visible(db, announcement_id, user)


@router.delete("/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement(announcement_id: int, user: CurrentUser, db: DbSession) -> Response:
    item = _get_visible(db, announcement_id, user)
    if item.author_id != user.id and user.role != Role.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only delete your own announcements")
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Admin moderation ----------


@router.get("/admin/queue", response_model=list[AnnouncementOut], tags=["admin"])
def moderation_queue(
    admin: AdminUser,
    db: DbSession,
    status_filter: Annotated[ModerationStatus, Query(alias="status")] = ModerationStatus.pending,
) -> list[Announcement]:
    stmt = (
        _query()
        .where(Announcement.status == status_filter)
        .order_by(Announcement.created_at.asc(), Announcement.id.asc())
    )
    return list(db.scalars(stmt))


@router.post("/{announcement_id}/approve", response_model=AnnouncementOut, tags=["admin"])
def approve_announcement(announcement_id: int, admin: AdminUser, db: DbSession) -> Announcement:
    item = _get(db, announcement_id)
    moderation.approve(item, admin)
    db.commit()
    return _get(db, announcement_id)


@router.post("/{announcement_id}/reject", response_model=AnnouncementOut, tags=["admin"])
def reject_announcement(announcement_id: int, body: RejectIn, admin: AdminUser, db: DbSession) -> Announcement:
    item = _get(db, announcement_id)
    moderation.reject(item, admin, body.reason)
    db.commit()
    return _get(db, announcement_id)
