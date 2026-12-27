"""Asking for permission: leave, a purchase, or something else."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import OrganizationRecordMixin, user_reference
from app.models.organization_unit import OrganizationUnit
from app.models.user import User


class StaffRequest(OrganizationRecordMixin, Base):
    __tablename__ = "staff_requests"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('leave', 'purchase', 'other')", name="ck_staff_requests_kind"
        ),
        CheckConstraint(
            "status IN ('waiting', 'approved', 'rejected', 'cancelled')",
            name="ck_staff_requests_status",
        ),
        CheckConstraint("ends_on >= starts_on", name="ck_staff_requests_dates"),
        CheckConstraint("amount >= 0", name="ck_staff_requests_amount"),
    )

    requester_id: Mapped[uuid.UUID] = user_reference(required=True, index=True)
    # The person's department when they asked.
    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_units.id", ondelete="SET NULL"), nullable=True
    )
    # Where it waits now. Empty: with the owner and admins.
    current_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_units.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Only information. CYBREZ does not pay anything.
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="waiting", server_default="waiting"
    )

    requester: Mapped[User] = relationship(foreign_keys=[requester_id])
    unit: Mapped[OrganizationUnit | None] = relationship(foreign_keys=[unit_id])
    events: Mapped[list["StaffRequestEvent"]] = relationship(
        order_by="StaffRequestEvent.id", cascade="all, delete-orphan"
    )


class StaffRequestEvent(Base):
    """One step. There is no address to change or delete a step."""

    __tablename__ = "staff_request_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("staff_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID | None] = user_reference()
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id])
