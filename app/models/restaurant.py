"""A restaurant: its menu, its tables with a QR code, and the guests' orders.

A restaurant belongs to one organization. That is a "restaurant" organization,
or a hotel that switched on its own restaurant.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.guest_links import new_guest_token
from app.database.base import Base
from app.models.mixins import OrganizationRecordMixin


class Restaurant(OrganizationRecordMixin, Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_restaurants_organization"),
    )

    # Closed means that guests can read the menu, but cannot order.
    is_open: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    # Told to the guest with the bill, for example a till number.
    payment_note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    organization = relationship("Organization")


class RestaurantTable(OrganizationRecordMixin, Base):
    """A place with its own QR code: a table, the bar, or "Takeaway"."""

    __tablename__ = "restaurant_tables"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_restaurant_tables_name"),
    )

    name: Mapped[str] = mapped_column(String(40), nullable=False)
    token: Mapped[str] = mapped_column(
        String(64), default=new_guest_token, unique=True, nullable=False
    )


class MenuItem(OrganizationRecordMixin, Base):
    __tablename__ = "restaurant_menu_items"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "section", "name", name="uq_restaurant_menu_items_name"
        ),
        CheckConstraint("price >= 0", name="ck_restaurant_menu_items_price"),
    )

    # The heading on the menu, such as "Drinks".
    section: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_available: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )


class RestaurantOrder(OrganizationRecordMixin, Base):
    __tablename__ = "restaurant_orders"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "number", name="uq_restaurant_orders_number"
        ),
        UniqueConstraint(
            "organization_id", "request_key", name="uq_restaurant_orders_request_key"
        ),
        CheckConstraint(
            "status IN ('new', 'cooking', 'ready', 'served', 'cancelled')",
            name="ck_restaurant_orders_status",
        ),
        CheckConstraint("total >= 0", name="ck_restaurant_orders_total"),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Lets the guest follow this order without an account.
    token: Mapped[str] = mapped_column(
        String(64), default=new_guest_token, unique=True, nullable=False
    )
    # Made by the guest's phone, so sending twice does not order twice.
    request_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    table_id: Mapped[int | None] = mapped_column(
        ForeignKey("restaurant_tables.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # A hotel guest: the order goes on the bill of this stay.
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("hotel_bookings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Stays the same on the bill, even if the guest moves to another room.
    on_room_bill: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    # Where the food goes, such as "Table 4". Kept if the table is removed.
    place: Mapped[str] = mapped_column(String(120), nullable=False)
    guest_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="new", server_default="new", nullable=False, index=True
    )
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    lines: Mapped[list["RestaurantOrderLine"]] = relationship(
        cascade="all, delete-orphan", order_by="RestaurantOrderLine.id"
    )

    @property
    def is_paid(self) -> bool:
        return self.paid_at is not None


class RestaurantOrderLine(Base):
    """What was ordered, with the name and price of that moment."""

    __tablename__ = "restaurant_order_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_restaurant_order_lines_quantity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("restaurant_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
