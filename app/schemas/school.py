from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.schemas.school_ai_policy import CourseAiPolicy


class SchoolRoomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class SchoolRoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)


class SchoolRoomResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    name: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolCourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    lecturer_id: UUID


class SchoolCourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    lecturer_id: UUID | None = None


class SchoolCourseResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    name: str
    lecturer_id: UUID
    lecturer_name: str
    ai_policy: CourseAiPolicy
    ai_policy_note: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolCourseEnrollmentCreate(BaseModel):
    student_id: UUID


class SchoolCourseEnrollmentResponse(BaseModel):
    public_id: UUID
    course_id: UUID = Field(validation_alias="course_public_id")
    student_id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolStudentDirectInviteCreate(BaseModel):
    email: EmailStr
    unit_id: UUID | None = None


class SchoolStudentDirectInviteResponse(BaseModel):
    invitation_id: UUID
    acceptance_url: str
    conversation_id: UUID


class SchoolScheduleFields(BaseModel):
    course_id: UUID
    room_id: UUID
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be after start time.")
        return self


class SchoolScheduleCreate(SchoolScheduleFields):
    pass


class SchoolScheduleUpdate(BaseModel):
    course_id: UUID | None = None
    room_id: UUID | None = None
    weekday: int | None = Field(default=None, ge=0, le=6)
    start_time: time | None = None
    end_time: time | None = None

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.start_time is not None and self.end_time is not None:
            if self.end_time <= self.start_time:
                raise ValueError("End time must be after start time.")
        return self


class SchoolScheduleResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    course_id: UUID = Field(validation_alias="course_public_id")
    course_name: str
    room_id: UUID = Field(validation_alias="room_public_id")
    room_name: str
    lecturer_id: UUID
    lecturer_name: str
    weekday: int
    start_time: time
    end_time: time
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolEventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    event_date: date
    event_time: time
    place: str = Field(min_length=1, max_length=255)


class SchoolEventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    event_date: date | None = None
    event_time: time | None = None
    place: str | None = Field(default=None, min_length=1, max_length=255)


class SchoolEventResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    title: str
    event_date: date
    event_time: time
    place: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
