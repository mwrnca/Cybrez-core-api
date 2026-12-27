from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import optional_text, text
from app.schemas.shared_core import FromRecord

HousekeepingStatus = Literal["clean", "inspect", "ready"]
BookingStatus = Literal["booked", "checked_in", "checked_out", "cancelled"]
OrderStatus = Literal["new", "in_progress", "delivered", "cancelled"]
OrderCategory = Literal["food", "laundry", "request"]


class RoomTypeInput(BaseModel):
    name: text(80)
    description: optional_text(1000) = None
    capacity: int = Field(ge=1, le=50)


class RoomTypeResponse(FromRecord):
    public_id: UUID
    name: str
    description: str | None
    capacity: int


class RoomInput(BaseModel):
    number: text(20)
    room_type_id: UUID


class RoomResponse(FromRecord):
    public_id: UUID
    number: str
    room_type_public_id: UUID
    room_type_name: str
    capacity: int
    housekeeping_status: HousekeepingStatus
    housekeeping_note: str | None
    occupied: bool = False


class HousekeepingUpdate(BaseModel):
    status: HousekeepingStatus
    note: optional_text(255) = None


class BookingInput(BaseModel):
    room_id: UUID
    guest_name: text(160)
    guest_phone: optional_text(40) = None
    guests: int = Field(default=1, ge=1, le=50)
    check_in: date
    check_out: date
    notes: optional_text(2000) = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.check_out <= self.check_in:
            raise ValueError("Check-out must be after check-in.")
        if (self.check_out - self.check_in).days > 365:
            raise ValueError("A stay can be at most 365 nights.")
        return self


class BookingResponse(FromRecord):
    public_id: UUID
    room_public_id: UUID
    room_number: str
    guest_name: str
    guest_phone: str | None
    guests: int
    check_in: date
    check_out: date
    status: BookingStatus
    notes: str | None
    checked_in_at: datetime | None
    checked_out_at: datetime | None


class OrderInput(BaseModel):
    booking_id: UUID
    category: OrderCategory
    details: text(1000)


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderResponse(FromRecord):
    public_id: UUID
    booking_public_id: UUID
    guest_name: str
    room_number: str
    category: OrderCategory
    details: str
    status: OrderStatus
    created_at: datetime
