from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SchoolIntegrityReportResponse(BaseModel):
    public_id: UUID
    submission_id: UUID
    submission_version_id: UUID
    assignment_id: UUID
    student_id: UUID
    student_name: str
    version_number: int
    original_filename: str
    similarity_percent: Decimal
    matching_scope: Literal[
        "same_assignment",
        "earlier_school_submission",
    ] | None
    matching_passages: list[str]
    analysis_status: Literal[
        "complete",
        "incomplete",
        "no_text",
        "extraction_error",
    ]
    analysis_note: str | None
    ai_check_score_percent: Decimal | None
    ai_check_provider: str | None
    ai_checked_at: datetime | None
    ai_check_notice: str
    review_status: Literal[
        "needs_human_review",
        "reviewed",
        "dismissed",
    ]
    review_note: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SchoolIntegrityReportReview(BaseModel):
    review_status: Literal["reviewed", "dismissed"]
    review_note: str | None = Field(default=None, max_length=20000)

    model_config = ConfigDict(extra="forbid")
