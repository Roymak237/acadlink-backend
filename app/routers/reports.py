from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.deps import AdminUser, CurrentUser, DbSession
from app.models import Report, ReportStatus, utcnow
from app.schemas import ReportActionIn, ReportIn, ReportOut

router = APIRouter(prefix="/reports", tags=["reports"])


def _query():
    return select(Report).options(joinedload(Report.reporter))


def _get(db: DbSession, report_id: int) -> Report:
    report = db.scalar(_query().where(Report.id == report_id))
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return report


@router.post("", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def create_report(body: ReportIn, user: CurrentUser, db: DbSession) -> Report:
    report = Report(reporter_id=user.id, **body.model_dump())
    db.add(report)
    db.commit()
    return _get(db, report.id)


@router.get("/mine", response_model=list[ReportOut])
def my_reports(user: CurrentUser, db: DbSession) -> list[Report]:
    stmt = _query().where(Report.reporter_id == user.id).order_by(Report.created_at.desc(), Report.id.desc())
    return list(db.scalars(stmt))


# ---------- Admin ----------


@router.get("", response_model=list[ReportOut], tags=["admin"])
def list_reports(
    admin: AdminUser,
    db: DbSession,
    status_filter: Annotated[ReportStatus | None, Query(alias="status")] = None,
) -> list[Report]:
    stmt = _query()
    if status_filter:
        stmt = stmt.where(Report.status == status_filter)
    return list(db.scalars(stmt.order_by(Report.created_at.desc(), Report.id.desc())))


def _handle(db: DbSession, report_id: int, admin: AdminUser, new_status: ReportStatus, note: str | None) -> Report:
    report = _get(db, report_id)
    if report.status == ReportStatus.resolved:
        raise HTTPException(status.HTTP_409_CONFLICT, "Report is already resolved")
    report.status = new_status
    report.resolution_note = note
    report.handled_by_id = admin.id
    report.handled_at = utcnow()
    db.commit()
    return _get(db, report_id)


@router.post("/{report_id}/resolve", response_model=ReportOut, tags=["admin"])
def resolve_report(report_id: int, body: ReportActionIn, admin: AdminUser, db: DbSession) -> Report:
    return _handle(db, report_id, admin, ReportStatus.resolved, body.note)


@router.post("/{report_id}/escalate", response_model=ReportOut, tags=["admin"])
def escalate_report(report_id: int, body: ReportActionIn, admin: AdminUser, db: DbSession) -> Report:
    return _handle(db, report_id, admin, ReportStatus.escalated, body.note)
