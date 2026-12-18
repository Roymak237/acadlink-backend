from app.models import Announcement, ModerationStatus, Note, User, utcnow


def approve(item: Note | Announcement, admin: User) -> None:
    item.status = ModerationStatus.approved
    item.rejection_reason = None
    item.reviewed_by_id = admin.id
    item.reviewed_at = utcnow()


def reject(item: Note | Announcement, admin: User, reason: str | None) -> None:
    item.status = ModerationStatus.rejected
    item.rejection_reason = reason
    item.reviewed_by_id = admin.id
    item.reviewed_at = utcnow()
