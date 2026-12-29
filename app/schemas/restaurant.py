from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import Currency, Money, Price, optional_text, text
from app.schemas.shared_core import FromRecord

RestaurantOrderStatus = Literal["new", "cooking", "ready", "served", "cancelled"]


# --- For the people who work there ------------------------------------------


class ConnectedHotel(BaseModel):
    organization_id: UUID
    name: str


class RestaurantSettings(BaseModel):
    is_open: bool
    currency: str
    payment_note: str | None
    connected_hotels: list[ConnectedHotel]
    # What the person who asks may do, so the page shows the right buttons.
    can_manage: bool
    can_cook: bool
    can_disconnect: bool


class RestaurantSettingsInput(BaseModel):
    is_open: bool
    currency: Currency
    payment_note: optional_text(500) = None


class MenuItemInput(BaseModel):
    section: text(60)
    name: text(120)
    description: optional_text(500) = None
    price: Price


class MenuItemAvailable(BaseModel):
    is_available: bool


class MenuItemResponse(FromRecord):
    public_id: UUID
    section: str
    name: str
    description: str | None
    price: Money
    is_available: bool


class TablesInput(BaseModel):
    names: list[text(40)] = Field(min_length=1, max_length=100)


class TableInput(BaseModel):
    name: text(40)


class TableResponse(FromRecord):
    public_id: UUID
    name: str
    token: str


class OrderLineResponse(FromRecord):
    name: str
    price: Money
    quantity: int


class RestaurantOrderResponse(FromRecord):
    public_id: UUID
    number: int
    place: str
    guest_name: str | None
    note: str | None
    status: RestaurantOrderStatus
    total: Money
    on_room_bill: bool
    is_paid: bool
    created_at: datetime
    lines: list[OrderLineResponse]


class RestaurantOrderStatusUpdate(BaseModel):
    status: RestaurantOrderStatus


class RestaurantOrderPaid(BaseModel):
    paid: bool


class ItemSales(BaseModel):
    name: str
    quantity: int
    total: Money


class RestaurantReport(BaseModel):
    start: date
    end: date
    orders: int
    cancelled: int
    total: Money
    paid: Money
    on_room_bills: Money
    unpaid: Money
    items: list[ItemSales]


# --- For guests, without an account -----------------------------------------


class GuestMenuItem(FromRecord):
    public_id: UUID
    name: str
    description: str | None
    price: Money
    is_available: bool


class GuestMenuSection(BaseModel):
    name: str
    items: list[GuestMenuItem]


class GuestMenu(BaseModel):
    restaurant_name: str
    is_open: bool
    currency: str
    payment_note: str | None
    sections: list[GuestMenuSection]


class GuestTablePage(GuestMenu):
    table_name: str


class OrderLineInput(BaseModel):
    item_id: UUID
    quantity: Annotated[int, Field(ge=1, le=50)]


class GuestOrderInput(BaseModel):
    request_key: UUID
    lines: list[OrderLineInput] = Field(min_length=1, max_length=40)
    # What the guest saw. If a price changed meanwhile, they are asked again.
    expected_total: Decimal
    guest_name: optional_text(80) = None
    note: optional_text(500) = None

    @field_validator("lines")
    @classmethod
    def check_lines(cls, lines):
        if len({line.item_id for line in lines}) != len(lines):
            raise ValueError("Each dish can be in the order only once.")
        return lines


class GuestOrderResponse(BaseModel):
    token: str
    number: int
    restaurant_name: str
    place: str
    status: RestaurantOrderStatus
    note: str | None
    total: Money
    currency: str
    on_room_bill: bool
    is_paid: bool
    payment_note: str | None
    created_at: datetime
    lines: list[OrderLineResponse]
