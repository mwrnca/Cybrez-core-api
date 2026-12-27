import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.user import User


class SchoolCourse(Base):
    __tablename__ = "school_courses"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_school_course_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        unique=True,
        nullable=False,
        index=True,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    # Such as "LAW 101".
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_units.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    lecturer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ai_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_set", server_default="not_set"
    )
    ai_policy_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    lecturer: Mapped[User] = relationship(foreign_keys=[lecturer_id])
    unit = relationship("OrganizationUnit")
    enrollments = relationship(
        "SchoolCourseEnrollment",
        back_populates="course",
        cascade="all, delete-orphan",
    )

    @property
    def unit_public_id(self) -> uuid.UUID | None:
        return self.unit.public_id if self.unit else None

    @property
    def unit_name(self) -> str | None:
        return self.unit.name if self.unit else None

    @property
    def lecturer_name(self) -> str:
        return self.lecturer.full_name
