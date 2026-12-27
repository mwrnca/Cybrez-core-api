import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class SchoolCourseEnrollment(Base):
    __tablename__ = "school_course_enrollments"
    __table_args__ = (
        UniqueConstraint(
            "course_id",
            "student_id",
            name="uq_school_course_enrollment",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        unique=True,
        nullable=False,
        index=True,
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("school_courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("school_terms.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    course = relationship("SchoolCourse", back_populates="enrollments")
    term = relationship("SchoolTerm")

    @property
    def course_public_id(self) -> uuid.UUID:
        return self.course.public_id
