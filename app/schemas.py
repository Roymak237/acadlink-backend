import re
from datetime import datetime, timezone
from typing import Annotated, Generic, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    PlainSerializer,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models import ModerationStatus, Priority, ReportStatus, Role, to_naive_utc
from app.security import MAX_PASSWORD_BYTES


def _serialize_utc(value: datetime) -> str:
    return to_naive_utc(value).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


# Accepts any ISO datetime (naive values are treated as UTC), stores naive UTC,
# and always serializes with a trailing "Z" so clients parse it as UTC.
UTCDateTime = Annotated[
    datetime,
    AfterValidator(to_naive_utc),
    PlainSerializer(_serialize_utc, return_type=str, when_used="json"),
]


def _empty_to_none(value: str | None) -> str | None:
    return value or None


def _text(max_length: int, min_length: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)]


def _optional_text(max_length: int):
    inner = Annotated[str, StringConstraints(strip_whitespace=True, max_length=max_length)]
    return Annotated[inner | None, AfterValidator(_empty_to_none)]


WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_RRULE_RE = re.compile(r"^FREQ=WEEKLY;BYDAY=([A-Z]{2}(?:,[A-Z]{2})*)$")
_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


def _validate_rrule(value: str | None) -> str | None:
    if not value:
        return None
    match = _RRULE_RE.match(value.strip())
    if not match:
        raise ValueError("recurrence_rule must look like FREQ=WEEKLY;BYDAY=MO,WE")
    days = match.group(1).split(",")
    if any(day not in WEEKDAYS for day in days) or len(set(days)) != len(days):
        raise ValueError("BYDAY must list unique days from MO,TU,WE,TH,FR,SA,SU")
    ordered = sorted(days, key=WEEKDAYS.index)
    return f"FREQ=WEEKLY;BYDAY={','.join(ordered)}"


RecurrenceRule = Annotated[str | None, AfterValidator(_validate_rrule)]
Color = Annotated[str, StringConstraints(pattern=_COLOR_PATTERN)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


_T = TypeVar("_T")


class PageOut(BaseModel, Generic[_T]):
    items: list[_T]
    total: int
    page: int
    page_size: int
    pages: int


# ---------- Auth ----------


class RegisterIn(BaseModel):
    email: EmailStr
    name: _text(120)
    password: str = Field(min_length=8)
    admin_code: _optional_text(256) = None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class LoginIn(BaseModel):
    # Plain string, not EmailStr: login only looks the account up, and admin
    # accounts made with the CLI may use internal domains like *.local.
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class UserOut(ORMModel):
    id: int
    email: str
    name: str
    role: Role
    is_active: bool
    created_at: UTCDateTime


class ProfileUpdateIn(BaseModel):
    name: _text(120)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)

    @field_validator("new_password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
        return value


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Timetable ----------


class EventIn(BaseModel):
    title: _text(200)
    start_time: UTCDateTime
    end_time: UTCDateTime
    recurrence_rule: RecurrenceRule = None
    color: Color = "#3B82F6"
    location: _optional_text(200) = None
    notes: _optional_text(5000) = None

    @model_validator(mode="after")
    def end_after_start(self) -> "EventIn":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class EventUpdate(BaseModel):
    """Partial update. Only fields that are sent are changed; send null to clear optional ones."""

    title: _text(200) | None = None
    start_time: UTCDateTime | None = None
    end_time: UTCDateTime | None = None
    recurrence_rule: RecurrenceRule = None
    color: Color | None = None
    location: _optional_text(200) = None
    notes: _optional_text(5000) = None


class EventOut(ORMModel):
    id: int
    title: str
    start_time: UTCDateTime
    end_time: UTCDateTime
    recurrence_rule: str | None
    color: str
    location: str | None
    notes: str | None
    created_at: UTCDateTime
    updated_at: UTCDateTime


# ---------- Notes ----------


class NoteOut(ORMModel):
    id: int
    title: str
    course: str
    description: str | None
    file_name: str
    file_size: int
    content_type: str
    status: ModerationStatus
    rejection_reason: str | None
    uploader_id: int
    uploader_name: str
    created_at: UTCDateTime
    reviewed_at: UTCDateTime | None


class DownloadLinkOut(BaseModel):
    url: str
    expires_in_seconds: int


class NoteUpdate(BaseModel):
    """Partial metadata edit while a note is pending moderation."""

    title: _text(200) | None = None
    course: _text(50) | None = None
    description: _optional_text(2000) = None


# ---------- Announcements ----------


class AnnouncementIn(BaseModel):
    title: _text(200)
    course: _text(100) = "All Courses"
    content: _text(10000)
    priority: Priority = Priority.medium


class AnnouncementUpdate(BaseModel):
    """Partial edit while an announcement is pending moderation."""

    title: _text(200) | None = None
    course: _text(100) | None = None
    content: _text(10000) | None = None
    priority: Priority | None = None


class AnnouncementOut(ORMModel):
    id: int
    title: str
    course: str
    content: str
    priority: Priority
    status: ModerationStatus
    rejection_reason: str | None
    author_id: int
    author_name: str
    created_at: UTCDateTime
    reviewed_at: UTCDateTime | None


# ---------- Moderation ----------


class RejectIn(BaseModel):
    reason: _optional_text(500) = None


# ---------- Reports ----------


class ReportIn(BaseModel):
    type: _text(50)
    reported_user: _optional_text(255) = None
    content: _text(5000)
    priority: Priority = Priority.medium


class ReportActionIn(BaseModel):
    note: _optional_text(500) = None


class ReportOut(ORMModel):
    id: int
    type: str
    reported_user: str | None
    content: str
    priority: Priority
    status: ReportStatus
    resolution_note: str | None
    reporter_id: int
    reporter_name: str
    created_at: UTCDateTime
    handled_at: UTCDateTime | None


# ---------- Admin ----------


class ActivityItem(BaseModel):
    kind: str
    title: str
    status: str
    created_at: UTCDateTime


class StatsOut(BaseModel):
    pending_notes: int
    pending_announcements: int
    total_users: int
    active_reports: int
    recent_activity: list[ActivityItem]


class RoleUpdateIn(BaseModel):
    role: Role


class UserStatusIn(BaseModel):
    is_active: bool
