import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import OrganizationRecordMixin, user_reference
from app.models.user import User


class LogisticsVehicle(OrganizationRecordMixin, Base):
    __tablename__ = "logistics_vehicles"
    __table_args__ = (
        UniqueConstraint("organization_id", "plate", name="uq_logistics_vehicles_plate"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    plate: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class LogisticsDriver(OrganizationRecordMixin, Base):
    """A member who may be given deliveries."""

    __tablename__ = "logistics_drivers"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_logistics_drivers_user"),
    )

    user_id: Mapped[uuid.UUID] = user_reference(required=True, index=True)

    user: Mapped[User] = relationship(foreign_keys=[user_id])

    @property
    def full_name(self) -> str:
        return self.user.full_name


class Delivery(OrganizationRecordMixin, Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint("scheduled_end > scheduled_start", name="ck_deliveries_times"),
        CheckConstraint(
            "status IN ('pending', 'assigned', 'picked_up', 'in_transit', "
            "'delivered', 'failed')",
            name="ck_deliveries_status",
        ),
    )

    title: Mapped[str] = mapped_column(String(160), nullable=False)
    pickup_address: Mapped[str] = mapped_column(String(255), nullable=False)
    dropoff_address: Mapped[str] = mapped_column(String(255), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(160), nullable=False)
    recipient_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    route_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    scheduled_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", nullable=False
    )
    driver_id: Mapped[uuid.UUID | None] = user_reference(index=True)
    vehicle_id: Mapped[int | None] = mapped_column(
        ForeignKey("logistics_vehicles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    proof_storage_key: Mapped[str | None] = mapped_column(
        String(80), unique=True, nullable=True
    )
    picked_up_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = user_reference()

    driver: Mapped[User | None] = relationship(foreign_keys=[driver_id])
    vehicle: Mapped[LogisticsVehicle | None] = relationship()

    @property
    def driver_name(self) -> str | None:
        return self.driver.full_name if self.driver else None

    @property
    def vehicle_public_id(self) -> uuid.UUID | None:
        return self.vehicle.public_id if self.vehicle else None

    @property
    def vehicle_name(self) -> str | None:
        return f"{self.vehicle.name} ({self.vehicle.plate})" if self.vehicle else None


class DeliveryNote(OrganizationRecordMixin, Base):
    __tablename__ = "delivery_notes"

    delivery_id: Mapped[int] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[uuid.UUID | None] = user_reference()
    body: Mapped[str] = mapped_column(Text, nullable=False)

    author: Mapped[User | None] = relationship(foreign_keys=[author_id])

    @property
    def author_name(self) -> str:
        return self.author.full_name if self.author else "Former member"
