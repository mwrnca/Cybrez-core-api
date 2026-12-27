from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, field_validator, model_validator

from app.schemas.common import optional_text, text
from app.schemas.shared_core import FromRecord

DeliveryStatus = Literal[
    "pending", "assigned", "picked_up", "in_transit", "delivered", "failed"
]


class VehicleInput(BaseModel):
    name: text(80)
    plate: text(20)
    is_active: bool = True

    @field_validator("plate")
    @classmethod
    def tidy_plate(cls, value: str) -> str:
        return " ".join(value.upper().split())


class VehicleResponse(FromRecord):
    public_id: UUID
    name: str
    plate: str
    is_active: bool


class DriverInput(BaseModel):
    user_id: UUID


class DriverResponse(FromRecord):
    user_id: UUID
    full_name: str


class DeliveryInput(BaseModel):
    title: text(160)
    pickup_address: text(255)
    dropoff_address: text(255)
    recipient_name: text(160)
    recipient_phone: optional_text(40) = None
    route_notes: optional_text(2000) = None
    scheduled_start: AwareDatetime
    scheduled_end: AwareDatetime

    @model_validator(mode="after")
    def check_times(self):
        if self.scheduled_end <= self.scheduled_start:
            raise ValueError("The end must be after the start.")
        if self.scheduled_end - self.scheduled_start > timedelta(days=14):
            raise ValueError("A delivery can take at most 14 days.")
        return self


class DeliveryAssign(BaseModel):
    driver_id: UUID
    vehicle_id: UUID


class DeliveryStatusUpdate(BaseModel):
    status: Literal["pending", "picked_up", "in_transit", "failed"]
    reason: optional_text(500) = None

    @model_validator(mode="after")
    def check_reason(self):
        if self.status == "failed" and not self.reason:
            raise ValueError("Write why the delivery failed.")
        return self


class DeliveryResponse(FromRecord):
    public_id: UUID
    title: str
    pickup_address: str
    dropoff_address: str
    recipient_name: str
    recipient_phone: str | None
    route_notes: str | None
    scheduled_start: datetime
    scheduled_end: datetime
    status: DeliveryStatus
    driver_id: UUID | None
    driver_name: str | None
    vehicle_public_id: UUID | None
    vehicle_name: str | None
    failure_reason: str | None
    received_by: str | None
    picked_up_at: datetime | None
    finished_at: datetime | None


class DeliveryNoteInput(BaseModel):
    body: text(2000)


class DeliveryNoteResponse(FromRecord):
    public_id: UUID
    author_name: str
    body: str
    created_at: datetime
