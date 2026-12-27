from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

StudentStatus = Literal["active", "deferred", "suspended", "withdrawn", "graduated"]


def _text(length: int):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=length),
    ]


class ProgrammeInput(BaseModel):
    name: _text(160)
    years: int = Field(default=4, ge=1, le=10)
    unit_id: UUID | None = None


class ProgrammeResponse(BaseModel):
    public_id: UUID
    name: str
    years: int
    unit_id: UUID | None
    unit_name: str | None
    student_count: int
    can_manage: bool


class ProgrammeCourseInput(BaseModel):
    year: int = Field(ge=1, le=10)
    semester: int = Field(ge=1, le=3)
    is_required: bool = True


class ProgrammeCourseResponse(ProgrammeCourseInput):
    course_id: UUID
    code: str | None
    name: str
    lecturer_name: str


class TermInput(BaseModel):
    name: _text(80)
    number: int | None = Field(default=None, ge=1, le=3)
    starts_on: date
    ends_on: date
    registration_opens_on: date | None = None
    registration_closes_on: date | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.ends_on <= self.starts_on:
            raise ValueError("The end must be after the start.")
        opens, closes = self.registration_opens_on, self.registration_closes_on
        if (opens is None) != (closes is None):
            raise ValueError("Give both registration dates, or none.")
        if opens and closes < opens:
            raise ValueError("Registration cannot close before it opens.")
        return self


class TermResponse(BaseModel):
    public_id: UUID
    name: str
    number: int | None
    starts_on: date | None
    ends_on: date | None
    registration_opens_on: date | None
    registration_closes_on: date | None
    is_current: bool
    registration_open: bool


class StudentUpdate(BaseModel):
    admission_number: _text(40) | None = None
    unit_id: UUID | None = None
    programme_id: UUID | None = None
    year: int | None = Field(default=None, ge=1, le=10)
    intake: _text(80) | None = None


class StatusUpdate(BaseModel):
    status: StudentStatus
    reason: _text(1000)


class StatusChange(BaseModel):
    from_status: StudentStatus
    to_status: StudentStatus
    reason: str
    actor_name: str
    created_at: datetime


class StudentResponse(BaseModel):
    user_id: UUID
    full_name: str
    email: str
    admission_number: str | None
    unit_id: UUID | None
    unit_name: str | None
    programme_id: UUID | None
    programme_name: str | None
    year: int | None
    intake: str | None
    status: StudentStatus
    is_complete: bool
    can_edit: bool


class StudentDetail(StudentResponse):
    history: list[StatusChange]
    courses: list["StudentCourse"]


class StudentCourse(BaseModel):
    course_id: UUID
    code: str | None
    name: str
    lecturer_name: str
    term_name: str | None


class CoursePerson(BaseModel):
    """All that a lecturer sees about a student."""

    user_id: UUID
    full_name: str
    admission_number: str | None


class ClassAdd(BaseModel):
    unit_id: UUID


class ClassAdded(BaseModel):
    added: int
    already_there: int


class RegistrationInput(BaseModel):
    course_ids: list[UUID] = Field(min_length=1, max_length=20)


class RegistrationNote(BaseModel):
    note: _text(1000)


class RegistrationResponse(BaseModel):
    public_id: UUID
    student_id: UUID
    student_name: str
    admission_number: str | None
    programme_name: str | None
    year: int | None
    term_name: str
    status: Literal["submitted", "returned", "approved"]
    note: str | None
    decided_by_name: str | None
    decided_at: datetime | None
    courses: list[StudentCourse]
    can_decide: bool


class OfferedCourse(ProgrammeCourseResponse):
    already_taken: bool


class RegistrationOptions(BaseModel):
    """can_register is false with a reason in ``problem``."""

    can_register: bool
    problem: str | None
    term: TermResponse | None
    offered: list[OfferedCourse]
    registration: RegistrationResponse | None


class HomeClass(BaseModel):
    course_name: str
    room_name: str
    start_time: time
    end_time: time


class HomeAssignment(BaseModel):
    assignment_id: UUID
    course_id: UUID
    course_name: str
    title: str
    due_at: datetime


class HomeFeedback(HomeAssignment):
    grade: Decimal | None
    feedback: str | None


class StudentHome(BaseModel):
    student: StudentResponse
    term: TermResponse | None
    courses: list[StudentCourse]
    classes_today: list[HomeClass]
    due: list[HomeAssignment]
    feedback: list[HomeFeedback]


StudentDetail.model_rebuild()
