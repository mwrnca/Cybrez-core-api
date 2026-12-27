"""Students as real records: what they study, when, and with which status."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import OrganizationRecordMixin, user_reference
from app.models.organization_unit import OrganizationUnit
from app.models.school_course import SchoolCourse
from app.models.user import User

STUDENT_STATUSES = ("active", "deferred", "suspended", "withdrawn", "graduated")


class SchoolProgramme(OrganizationRecordMixin, Base):
    """What a student is admitted to study, such as "Bachelor of Laws"."""

    __tablename__ = "school_programmes"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_school_programme_name"),
        CheckConstraint("years BETWEEN 1 AND 10", name="ck_school_programmes_years"),
    )

    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_units.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    years: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    unit: Mapped[OrganizationUnit | None] = relationship()


class SchoolTerm(OrganizationRecordMixin, Base):
    """A semester or a term. Old enrollments are in one without dates."""

    __tablename__ = "school_terms"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_school_term_name"),
        CheckConstraint("ends_on > starts_on", name="ck_school_terms_dates"),
        CheckConstraint(
            "registration_closes_on >= registration_opens_on",
            name="ck_school_terms_registration",
        ),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    # Semester 1, 2 or 3 of the year. It decides which courses are offered.
    number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    registration_opens_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    registration_closes_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class SchoolProgrammeCourse(Base):
    """A course that a programme offers in one year and semester."""

    __tablename__ = "school_programme_courses"
    __table_args__ = (
        UniqueConstraint("programme_id", "course_id", name="uq_school_programme_course"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    programme_id: Mapped[int] = mapped_column(
        ForeignKey("school_programmes.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("school_courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    semester: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False)

    course: Mapped[SchoolCourse] = relationship()


class SchoolStudent(OrganizationRecordMixin, Base):
    __tablename__ = "school_students"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_school_student_user"),
        UniqueConstraint(
            "organization_id", "admission_number", name="uq_school_student_number"
        ),
        CheckConstraint(
            "status IN ('active', 'deferred', 'suspended', 'withdrawn', 'graduated')",
            name="ck_school_students_status",
        ),
    )

    user_id: Mapped[uuid.UUID] = user_reference(required=True, index=True)
    # These stay empty until someone fills them in. Never invent them.
    admission_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_units.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    programme_id: Mapped[int | None] = mapped_column(
        ForeignKey("school_programmes.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    intake: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    unit: Mapped[OrganizationUnit | None] = relationship()
    programme: Mapped[SchoolProgramme | None] = relationship()
    history: Mapped[list["SchoolStudentStatusChange"]] = relationship(
        order_by="SchoolStudentStatusChange.id", cascade="all, delete-orphan"
    )


class SchoolStudentStatusChange(Base):
    __tablename__ = "school_student_status_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("school_students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = user_reference()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    actor: Mapped[User | None] = relationship(foreign_keys=[changed_by])


class SchoolRegistration(OrganizationRecordMixin, Base):
    """The courses a student asks to take in one semester."""

    __tablename__ = "school_registrations"
    __table_args__ = (
        UniqueConstraint("student_id", "term_id", name="uq_school_registration"),
        CheckConstraint(
            "status IN ('submitted', 'returned', 'approved')",
            name="ck_school_registrations_status",
        ),
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("school_students.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("school_terms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[uuid.UUID | None] = user_reference()
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    student: Mapped[SchoolStudent] = relationship()
    term: Mapped[SchoolTerm] = relationship()
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by])
    courses: Mapped[list[SchoolCourse]] = relationship(
        secondary="school_registration_courses", order_by="SchoolCourse.name"
    )


class SchoolRegistrationCourse(Base):
    __tablename__ = "school_registration_courses"

    registration_id: Mapped[int] = mapped_column(
        ForeignKey("school_registrations.id", ondelete="CASCADE"), primary_key=True
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("school_courses.id", ondelete="CASCADE"), primary_key=True
    )
