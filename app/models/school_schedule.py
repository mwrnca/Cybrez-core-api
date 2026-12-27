import uuid
from datetime import datetime, time

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.school_course import SchoolCourse
from app.models.school_room import SchoolRoom


class SchoolSchedule(Base):
    __tablename__ = "school_schedules"
    __table_args__ = (
        CheckConstraint(
            "weekday >= 0 AND weekday <= 6",
            name="ck_school_schedules_weekday",
        ),
        CheckConstraint(
            "start_time < end_time",
            name="ck_school_schedules_time_range",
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
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    course_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    room_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_rooms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Empty: the class is there every semester.
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("school_terms.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    course: Mapped[SchoolCourse] = relationship()
    room: Mapped[SchoolRoom] = relationship()
    term = relationship("SchoolTerm")

    @property
    def term_public_id(self) -> uuid.UUID | None:
        return self.term.public_id if self.term else None

    @property
    def term_name(self) -> str | None:
        return self.term.name if self.term else None

    @property
    def course_public_id(self) -> uuid.UUID:
        return self.course.public_id

    @property
    def course_name(self) -> str:
        return self.course.name

    @property
    def room_public_id(self) -> uuid.UUID:
        return self.room.public_id

    @property
    def room_name(self) -> str:
        return self.room.name

    @property
    def lecturer_id(self) -> uuid.UUID:
        return self.course.lecturer_id

    @property
    def lecturer_name(self) -> str:
        return self.course.lecturer_name
