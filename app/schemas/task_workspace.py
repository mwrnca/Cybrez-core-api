from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class WorkspaceOrganization(BaseModel):
    public_id: UUID
    name: str
    description: str | None = None
    logo_url: str | None = None


class WorkspaceProject(BaseModel):
    public_id: UUID
    name: str
    description: str | None = None


class WorkspaceUnit(BaseModel):
    public_id: UUID
    name: str
    description: str | None = None
    parent_unit_id: UUID | None = None


class WorkspacePerson(BaseModel):
    public_id: UUID
    full_name: str


class TaskWorkspaceResponse(BaseModel):
    task_public_id: UUID
    title: str
    description: str | None
    status: str
    priority: str
    due_date: datetime | None
    is_archived: bool

    project: WorkspaceProject
    organization: WorkspaceOrganization
    project_completed: bool
    workspace_blocks: list[dict] | None = None

    organization_unit: WorkspaceUnit | None
    organization_units: list[WorkspaceUnit]

    assignee: WorkspacePerson | None
    reviewer: WorkspacePerson | None = None
    # Who this goes to when it is submitted.
    approvers: list[WorkspacePerson] = []
    needs_approval: bool = False
    can_manage: bool = False
    can_approve: bool = False
    # What was handed in, and why it was returned.
    result: str | None = None
    reviewer_feedback: str | None = None

    tools: list[dict]
    activity: list[dict]