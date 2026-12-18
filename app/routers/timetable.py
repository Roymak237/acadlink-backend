from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.models import TimetableEvent
from app.schemas import EventIn, EventOut, EventUpdate

router = APIRouter(prefix="/timetable/events", tags=["timetable"])

_REQUIRED_FIELDS = {"title", "start_time", "end_time", "color"}


def _get_own_event(db: DbSession, user_id: int, event_id: int) -> TimetableEvent:
    event = db.get(TimetableEvent, event_id)
    # Other users' events look exactly like missing ones.
    if event is None or event.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    return event


@router.get("", response_model=list[EventOut])
def list_events(user: CurrentUser, db: DbSession) -> list[TimetableEvent]:
    stmt = select(TimetableEvent).where(TimetableEvent.user_id == user.id).order_by(TimetableEvent.start_time)
    return list(db.scalars(stmt))


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(body: EventIn, user: CurrentUser, db: DbSession) -> TimetableEvent:
    event = TimetableEvent(user_id=user.id, **body.model_dump())
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, user: CurrentUser, db: DbSession) -> TimetableEvent:
    return _get_own_event(db, user.id, event_id)


@router.patch("/{event_id}", response_model=EventOut)
def update_event(event_id: int, body: EventUpdate, user: CurrentUser, db: DbSession) -> TimetableEvent:
    event = _get_own_event(db, user.id, event_id)
    changes = body.model_dump(exclude_unset=True)

    cleared = sorted(name for name in _REQUIRED_FIELDS if name in changes and changes[name] is None)
    if cleared:
        raise HTTPException(422, f"These fields can't be null: {', '.join(cleared)}")

    start = changes.get("start_time", event.start_time)
    end = changes.get("end_time", event.end_time)
    if end <= start:
        raise HTTPException(422, "end_time must be after start_time")

    for name, value in changes.items():
        setattr(event, name, value)
    db.commit()
    db.refresh(event)
    return event


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, user: CurrentUser, db: DbSession) -> Response:
    event = _get_own_event(db, user.id, event_id)
    db.delete(event)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
