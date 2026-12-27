from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TaskPriority, TaskStatus


class TaskBase(BaseModel):
    title: str
    description: str | None = None
    status: TaskStatus
    priority: TaskPriority
    assignee_id: UUID | None = None
    reviewer_id: UUID | None = None
    organization_unit_id: UUID | None = None
    due_date: datetime | None = None


class TaskCreate(TaskBase):
    # Empty: yes for a department's task or when an approver is chosen.
    needs_approval: bool | None = None


class TaskUpdate(TaskBase):
    needs_approval: bool | None = None


class TaskResultSubmit(BaseModel):
    result: str = Field(min_length=1)


class TaskReviewReturn(BaseModel):
    feedback: str = Field(min_length=1)


class TaskResponse(TaskBase):
    public_id: UUID
    project_public_id: UUID

    organization_unit_id: UUID | None = Field(
        default=None,
        validation_alias="organization_unit_public_id",
        serialization_alias="organization_unit_id",
    )

    assignee_id: UUID | None = Field(
        default=None,
        validation_alias="assignee_public_id",
    )
    
    reviewer_id: UUID | None = Field(
        default=None,
        validation_alias="reviewer_public_id",
    )

    needs_approval: bool = False
    result: str | None = None
    reviewer_feedback: str | None = None
    submitted_at: datetime | None = None
    reviewed_at: datetime | None = None

    created_at: datetime
    updated_at: datetime
    is_archived: bool

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
    )