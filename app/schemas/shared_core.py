from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator

from app.schemas.common import optional_text, text


class FromRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class EventInput(BaseModel):
    title: text(160)
    description: optional_text(2000) = None
    place: optional_text(255) = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_times(self):
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise ValueError("The end must be after the start.")
        return self


class EventResponse(FromRecord):
    public_id: UUID
    organization_id: UUID
    title: str
    description: str | None
    place: str | None
    starts_at: datetime
    ends_at: datetime | None


class CalendarItem(BaseModel):
    """One thing on the calendar.

    Tasks and events have an exact moment (``starts_at``). Classes and hotel
    stays only have a local date and clock time.
    """

    kind: Literal["task", "deadline", "event", "class", "delivery"]
    public_id: UUID
    title: str
    detail: str | None = None
    organization_id: UUID
    organization_name: str
    url: str
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    local_date: date | None = None
    local_start: time | None = None
    local_end: time | None = None
    can_edit: bool = False


class AnnouncementInput(BaseModel):
    title: text(160)
    body: text(5000)


class AnnouncementResponse(FromRecord):
    public_id: UUID
    title: str
    body: str
    author_name: str
    created_at: datetime
    updated_at: datetime


class MemberMessageInput(BaseModel):
    recipient_id: UUID
    body: text(4000)


class MessageRecipient(BaseModel):
    user_id: UUID
    full_name: str
    role: str


class TaskAttachmentResponse(FromRecord):
    public_id: UUID
    original_filename: str
    file_size_bytes: int
    uploader_name: str
    created_at: datetime
    can_delete: bool = False


class DashboardNumber(BaseModel):
    key: str
    label: str
    value: int


class OrganizationDashboard(BaseModel):
    open_tasks: int
    overdue_tasks: int
    upcoming_events: int
    type_numbers: list[DashboardNumber]


class SetupStep(BaseModel):
    key: str
    title: str
    done: bool
    path: str


class SetupChecklist(BaseModel):
    dismissed: bool
    steps: list[SetupStep]


class ImportRow(BaseModel):
    row: int
    email: str
    role: str
    department: str
    position: str
    job_title: str | None
    status: Literal["ready", "invited", "error"]
    message: str


class ImportResult(BaseModel):
    ready: int
    invited: int
    errors: int
    rows: list[ImportRow]


class AuditLogEntry(BaseModel):
    public_id: UUID
    action: str
    target_type: str
    description: str
    user_id: UUID | None
    user_name: str
    created_at: datetime


class AuditLogPage(BaseModel):
    total: int
    items: list[AuditLogEntry]
    actions: list[str]
