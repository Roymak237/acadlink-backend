import logging
import time
import zipfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Note

logger = logging.getLogger("acadlink.uploads")

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_SIGNATURE = b"PK\x03\x04"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"

# OOXML files are ZIP containers. Check they really carry the expected
# document folder instead of accepting any ZIP renamed to .docx/.pptx/.xlsx.
OOXML_DIRS = {
    ".docx": "word/",
    ".pptx": "ppt/",
    ".xlsx": "xl/",
}


class UploadValidationError(ValueError):
    pass


def _head(path: Path, size: int = 1024) -> bytes:
    with path.open("rb") as file:
        return file.read(size)


def _looks_like_text(path: Path) -> bool:
    with path.open("rb") as file:
        while chunk := file.read(64 * 1024):
            if b"\x00" in chunk:
                return False
    return True


def validate_upload_content(path: Path, extension: str) -> None:
    """Check file bytes match the server-approved extension."""
    extension = extension.lower()
    head = _head(path)
    valid = False

    if extension == ".pdf":
        valid = head.startswith(b"%PDF-")
    elif extension in {".doc", ".ppt", ".xls"}:
        valid = head.startswith(OLE_SIGNATURE)
    elif extension in OOXML_DIRS:
        if head.startswith(ZIP_SIGNATURE):
            try:
                with zipfile.ZipFile(path) as archive:
                    names = [name.lstrip("/") for name in archive.namelist()]
                valid = "[Content_Types].xml" in names and any(
                    name.startswith(OOXML_DIRS[extension]) for name in names
                )
            except (OSError, zipfile.BadZipFile):
                valid = False
    elif extension == ".png":
        valid = head.startswith(PNG_SIGNATURE)
    elif extension in {".jpg", ".jpeg"}:
        valid = head.startswith(JPEG_SIGNATURE)
    elif extension in {".txt", ".md"}:
        valid = _looks_like_text(path)

    if not valid:
        raise UploadValidationError(f"File content does not match the {extension} extension")


def cleanup_orphan_uploads(
    db: Session,
    upload_dir: Path | None = None,
    *,
    min_age_seconds: float = 0,
) -> list[Path]:
    """Delete files in upload_dir that no notes.stored_name references.

    Files younger than min_age_seconds are skipped so an upload being written
    or awaiting its database commit is never swept away.
    """
    directory = upload_dir or get_settings().upload_path
    if not directory.is_dir():
        return []

    referenced = set(db.scalars(select(Note.stored_name)))
    cutoff = time.time() - min_age_seconds
    removed: list[Path] = []
    for entry in directory.iterdir():
        if not entry.is_file() or entry.name in referenced:
            continue
        try:
            if min_age_seconds > 0 and entry.stat().st_mtime > cutoff:
                continue
            entry.unlink()
            removed.append(entry)
            logger.info("Removed orphan upload %s", entry.name)
        except FileNotFoundError:
            continue
        except OSError:
            logger.warning("Could not remove orphan upload %s", entry, exc_info=True)
    return removed
