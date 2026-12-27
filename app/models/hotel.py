import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import OrganizationRecordMixin, user_reference


class HotelRoomType(OrganizationRecordMixin, Base):
    __tablename__ = "hotel_room_types"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_hotel_room_types_name"),
        CheckConstraint("capacity > 0", name="ck_hotel_room_types_capacity"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)


class HotelRoom(OrganizationRecordMixin, Base):
    __tablename__ = "hotel_rooms"
    __table_args__ = (
        UniqueConstraint("organization_id", "number", name="uq_hotel_rooms_number"),
        CheckConstraint(
            "housekeeping_status IN ('clean', 'inspect', 'ready')",
            name="ck_hotel_rooms_housekeeping_status",
        ),
    )

    number: Mapped[str] = mapped_column(String(20), nullable=False)
    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_room_types.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # "clean" means it still has to be cleaned, then inspected, then ready.
    housekeeping_status: Mapped[str] = mapped_column(
        String(20), default="ready", server_default="ready", nullable=False
    )
    housekeeping_note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    room_type: Mapped[HotelRoomType] = relationship()

    @property
    def room_type_public_id(self) -> uuid.UUID:
        return self.room_type.public_id

    @property
    def room_type_name(self) -> str:
        return self.room_type.name

    @property
    def capacity(self) -> int:
        return self.room_type.capacity


class HotelBooking(OrganizationRecordMixin, Base):
    __tablename__ = "hotel_bookings"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="ck_hotel_bookings_dates"),
        CheckConstraint("guests > 0", name="ck_hotel_bookings_guests"),
        CheckConstraint(
            "status IN ('booked', 'checked_in', 'checked_out', 'cancelled')",
            name="ck_hotel_bookings_status",
        ),
        # The database itself never allows two guests in one room.
        Index(
            "uq_hotel_bookings_one_guest_per_room",
            "room_id",
            unique=True,
            postgresql_where=text("status = 'checked_in'"),
        ),
        Index("ix_hotel_bookings_room_dates", "room_id", "check_in", "check_out"),
    )

    room_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_rooms.id", ondelete="CASCADE"), nullable=False
    )
    guest_name: Mapped[str] = mapped_column(String(160), nullable=False)
    guest_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    guests: Mapped[int] = mapped_column(Integer, nullable=False)
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    # The day the guest leaves. That night is free again.
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="booked", server_default="booked", nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    checked_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = user_reference()

    room: Mapped[HotelRoom] = relationship()

    @property
    def room_public_id(self) -> uuid.UUID:
        return self.room.public_id

    @property
    def room_number(self) -> str:
        return self.room.number


class HotelOrder(OrganizationRecordMixin, Base):
    __tablename__ = "hotel_orders"
    __table_args__ = (
        CheckConstraint(
            "category IN ('food', 'laundry', 'request')",
            name="ck_hotel_orders_category",
        ),
        CheckConstraint(
            "status IN ('new', 'in_progress', 'delivered', 'cancelled')",
            name="ck_hotel_orders_status",
        ),
    )

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="new", server_default="new", nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = user_reference()

    booking: Mapped[HotelBooking] = relationship()

    @property
    def booking_public_id(self) -> uuid.UUID:
        return self.booking.public_id

    @property
    def guest_name(self) -> str:
        return self.booking.guest_name

    @property
    def room_number(self) -> str:
        return self.booking.room.number
