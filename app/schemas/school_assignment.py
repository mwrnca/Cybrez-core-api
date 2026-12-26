from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SchoolAssignmentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    instructions: str = Field(min_length=1)
    due_at: datetime
    allowed_file_types: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt"],
        min_length=1,
        max_length=10,
    )
    max_file_size_bytes: int = Field(ge=1, le=100 * 1024 * 1024)

    @field_validator("allowed_file_types")
    @classmethod
    def normalize_file_types(cls, value: list[str]) -> list[str]:
        normalized = []
        for extension in value:
            extension = extension.strip().lower()
            if not extension:
                raise ValueError("File types must not be empty.")
            if not extension.startswith("."):
                extension = f".{extension}"
            if extension not in {".pdf", ".docx", ".txt"}:
                raise ValueError("Allowed file types are PDF, DOCX, and TXT.")
            if extension not in normalized:
                normalized.append(extension)
        return normalized

    @model_validator(mode="after")
    def validate_due_at(self):
        if self.due_at.tzinfo is None or self.due_at.utcoffset() is None:
            raise ValueError("The due date must include a time zone.")
        return self


class SchoolAssignmentResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    course_id: UUID = Field(validation_alias="course_public_id")
    course_name: str
    title: str
    instructions: str
    due_at: datetime
    allowed_file_types: list[str]
    max_file_size_bytes: int
    created_by: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolAssignmentListItem(SchoolAssignmentResponse):
    submission_status: Literal["submitted", "late", "missing"] | None = None
    submitted_at: datetime | None = None


class SchoolSubmissionVersionResponse(BaseModel):
    public_id: UUID
    version_number: int
    original_filename: str
    content_type: str
    file_size_bytes: int
    uploaded_at: datetime
    ai_used: bool | None
    ai_tools_used: list[str] | None
    ai_usage_note: str | None
    ai_policy_at_submission: str | None

    model_config = ConfigDict(from_attributes=True)


class SchoolSubmissionResponse(BaseModel):
    public_id: UUID
    assignment_id: UUID
    student_id: UUID
    student_name: str
    student_email: str
    submitted_at: datetime
    submission_status: Literal["submitted", "late"]
    grade: Decimal | None
    feedback: str | None
    versions: list[SchoolSubmissionVersionResponse]


class SchoolSubmissionListItem(BaseModel):
    submission_id: UUID | None
    student_id: UUID
    student_name: str
    student_email: str
    submission_status: Literal["submitted", "late", "missing"]
    submitted_at: datetime | None
    latest_version: SchoolSubmissionVersionResponse | None


class SchoolSubmissionFeedback(BaseModel):
    feedback: str | None = Field(default=None, max_length=20000)
    grade: Decimal | None = Field(default=None, ge=0, le=100)
