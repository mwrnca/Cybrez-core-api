from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

RequestKind = Literal["leave", "purchase", "other"]
RequestStatus = Literal["waiting", "approved", "rejected", "cancelled"]
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]


class StaffRequestCreate(BaseModel):
    kind: RequestKind
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
    ]
    details: str | None = Field(default=None, max_length=5000)
    starts_on: date | None = None
    ends_on: date | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def check_dates(self):
        if self.kind == "leave" and (self.starts_on is None or self.ends_on is None):
            raise ValueError("Leave needs a first and a last day.")
        if self.ends_on is not None and self.starts_on is None:
            raise ValueError("Choose the first day too.")
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("The last day cannot be before the first day.")
        return self


class RequestNote(BaseModel):
    note: Reason | None = None


class RequestReason(BaseModel):
    note: Reason


class RequestEvent(BaseModel):
    action: str
    actor_name: str
    note: str | None
    created_at: datetime


class StaffRequestResponse(BaseModel):
    public_id: UUID
    kind: RequestKind
    title: str
    details: str | None
    starts_on: date | None
    ends_on: date | None
    amount: Decimal | None
    status: RequestStatus
    requester_id: UUID
    requester_name: str
    unit_name: str | None
    # Who should answer now. Empty when it is finished.
    waiting_for: list[str]
    can_decide: bool
    can_send_up: bool
    can_cancel: bool
    events: list[RequestEvent]
    created_at: datetime
