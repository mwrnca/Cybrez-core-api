"""What a hotel guest sees and sends, without an account."""
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.schemas.common import Money, optional_text, text
from app.schemas.hotel import Bill, BookingStatus, OrderStatus
from app.schemas.restaurant import GuestMenu, GuestOrderInput, GuestOrderResponse
from app.schemas.shared_core import FromRecord


class StayRequest(FromRecord):
    category: str
    details: str
    status: OrderStatus
    created_at: datetime


class StayRestaurant(BaseModel):
    name: str
    is_open: bool


class StayPage(BaseModel):
    hotel_name: str
    guest_name: str
    room_number: str
    room_type: str
    check_in: date
    check_out: date
    guests: int
    status: BookingStatus
    self_check_in: bool
    # Why the button does not work now. None means that it works.
    check_in_problem: str | None
    check_out_problem: str | None
    arrival_note: str | None
    payment_note: str | None
    currency: str
    bill: Bill
    restaurant: StayRestaurant | None
    orders: list[GuestOrderResponse]
    requests: list[StayRequest]


class StayPlace(FromRecord):
    public_id: UUID
    name: str


class StayMenu(GuestMenu):
    """The menu, and the tables where the guest can also eat."""

    tables: list[StayPlace]


class StayOrderInput(GuestOrderInput):
    # Empty means: bring it to my room.
    table_id: UUID | None = None


class StayRequestInput(BaseModel):
    category: Literal["food", "laundry", "request"]
    details: text(1000)


class FreeRoomType(FromRecord):
    public_id: UUID
    name: str
    description: str | None
    capacity: int
    nightly_price: Money


class HotelPage(BaseModel):
    hotel_name: str
    description: str | None
    currency: str
    online_booking: bool
    # Only when the visitor chose dates.
    room_types: list[FreeRoomType]


class OnlineBookingInput(BaseModel):
    room_type_id: UUID
    guest_name: text(160)
    guest_phone: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=40, pattern=r"^\+?[0-9 ()-]{7,}$"
        ),
    ]
    guests: int = Field(default=1, ge=1, le=50)
    check_in: date
    check_out: date
    notes: optional_text(500) = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.check_out <= self.check_in:
            raise ValueError("You must leave after the day you arrive.")
        return self


class StayLink(BaseModel):
    token: str
