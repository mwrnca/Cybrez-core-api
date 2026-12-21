from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
