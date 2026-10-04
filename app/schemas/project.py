from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectBase(BaseModel):
    name: str = Field(max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(ProjectBase):
    pass


class ProjectResponse(ProjectBase):
    public_id: UUID
    organization_public_id: UUID
    created_at: datetime
    updated_at: datetime
    is_archived: bool
    is_completed: bool
    completed_at: datetime | None

    model_config = ConfigDict(
        from_attributes=True,
    )


class ProjectWorkspaceSnapshotEntry(BaseModel):
    task_public_id: UUID
    blocks: list[dict]


class ProjectCompleteRequest(BaseModel):
    workspaces: list[ProjectWorkspaceSnapshotEntry] = Field(default_factory=list)