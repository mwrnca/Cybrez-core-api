import uuid

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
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
        CheckConstraint(
            "position IN ('head', 'deputy', 'member')",
            name="ck_organization_unit_memberships_position",
        ),
        # One head for each department, and one main department for each person.
        Index(
            "uq_organization_unit_head",
            "organization_unit_id",
            unique=True,
            postgresql_where=text("position = 'head'"),
        ),
        Index(
            "uq_organization_unit_main",
            "organization_id",
            "user_id",
            unique=True,
            postgresql_where=text("is_main"),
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

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    position: Mapped[str] = mapped_column(
        String(20), nullable=False, default="member", server_default="member"
    )

    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)

    is_main: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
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