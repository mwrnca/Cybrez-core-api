import uuid

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class OrganizationUnitMembership(Base):
    __tablename__ = "organization_unit_memberships"

    __table_args__ = (
        UniqueConstraint(
            "organization_unit_id",
            "user_id",
            name="uq_organization_unit_user",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        unique=True,
        nullable=False,
        index=True,
    )

    organization_unit_id: Mapped[int] = mapped_column(
        ForeignKey(
            "organization_units.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.public_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    organization_unit = relationship(
        "OrganizationUnit",
        back_populates="memberships",
    )

    user = relationship(
        "User",
        back_populates="organization_unit_memberships",
    )

    @property
    def user_full_name(self):
        return self.user.full_name

    @property
    def user_email(self):
        return self.user.email