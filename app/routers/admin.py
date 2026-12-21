from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app.deps import AdminUser, DbSession
from app.models import Announcement, ModerationStatus, Note, Report, ReportStatus, Role, User
from app.pagination import PageQuery, page_out, paginate
from app.schemas import ActivityItem, PageOut, RoleUpdateIn, StatsOut, UserOut

router = APIRouter(prefix="/admin", tags=["admin"])

ACTIVITY_LIMIT = 10


@router.get("/stats", response_model=StatsOut)
def stats(admin: AdminUser, db: DbSession) -> StatsOut:
    def count(stmt) -> int:
        return db.scalar(stmt) or 0

    pending_notes = count(select(func.count(Note.id)).where(Note.status == ModerationStatus.pending))
    pending_announcements = count(
        select(func.count(Announcement.id)).where(Announcement.status == ModerationStatus.pending)
    )
    total_users = count(select(func.count(User.id)))
    active_reports = count(select(func.count(Report.id)).where(Report.status != ReportStatus.resolved))

    activity: list[ActivityItem] = []
    for note in db.scalars(select(Note).order_by(Note.created_at.desc()).limit(ACTIVITY_LIMIT)):
        activity.append(ActivityItem(kind="note", title=note.title, status=note.status.value, created_at=note.created_at))
    for item in db.scalars(select(Announcement).order_by(Announcement.created_at.desc()).limit(ACTIVITY_LIMIT)):
        activity.append(
            ActivityItem(kind="announcement", title=item.title, status=item.status.value, created_at=item.created_at)
        )
    for report in db.scalars(select(Report).order_by(Report.created_at.desc()).limit(ACTIVITY_LIMIT)):
        activity.append(
            ActivityItem(kind="report", title=report.type, status=report.status.value, created_at=report.created_at)
        )
    activity.sort(key=lambda a: a.created_at, reverse=True)

    return StatsOut(
        pending_notes=pending_notes,
        pending_announcements=pending_announcements,
        total_users=total_users,
        active_reports=active_reports,
        recent_activity=activity[:ACTIVITY_LIMIT],
    )


@router.get("/users", response_model=PageOut[UserOut])
def list_users(
    admin: AdminUser,
    db: DbSession,
    page: PageQuery,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PageOut[UserOut]:
    stmt = select(User)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(like), User.name.ilike(like)))
    stmt = stmt.order_by(User.created_at.desc(), User.id.desc())
    items, total = paginate(db, stmt, page)
    return page_out(items, total, page)


@router.patch("/users/{user_id}/role", response_model=UserOut)
def set_role(user_id: int, body: RoleUpdateIn, admin: AdminUser, db: DbSession) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == admin.id and body.role != Role.admin:
        # Stops the last admin from locking everyone out by accident.
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't remove your own admin role")
    user.role = body.role
    db.commit()
    db.refresh(user)
    return user
