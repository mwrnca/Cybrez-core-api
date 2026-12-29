import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.enums import OrganizationType
from app.models.mixins import SoftDeleteMixin


class Organization(SoftDeleteMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "organization_type IN "
            "('general', 'school', 'hotel', 'logistics', 'restaurant')",
            name="ck_organizations_organization_type",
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

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    slug: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    logo_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    is_directory_visible: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    organization_type: Mapped[str] = mapped_column(
        String(30),
        default=OrganizationType.GENERAL.value,
        server_default=OrganizationType.GENERAL.value,
        nullable=False,
    )

    # Schools only: "higher" (university, college) or "basic" (primary,
    # secondary). Empty means nobody has said yet.
    school_level: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    # For prices in a restaurant or hotel, such as "KES".
    currency: Mapped[str] = mapped_column(
        String(3),
        default="KES",
        server_default="KES",
        nullable=False,
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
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

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner = relationship(
        "User",
        back_populates="organizations",
        foreign_keys=[owner_id],
    )

    members = relationship(
        "Membership",
        back_populates="organization",
        cascade="all, delete-orphan",
    )

    invitations = relationship(
        "Invitation",
        back_populates="organization",
        cascade="all, delete-orphan",
    )

    projects = relationship(
        "Project",
        back_populates="organization",
        cascade="all, delete-orphan",
    )

    organization_units = relationship(
        "OrganizationUnit",
        back_populates="organization",
        cascade="all, delete-orphan",
    )