from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class WorkItem(BaseModel):
    public_id: UUID
    title: str
    project_name: str
    unit_name: str | None
    assignee_name: str | None
    status: str
    priority: str
    due_date: datetime | None
    submitted_at: datetime | None


class PersonLoad(BaseModel):
    user_id: UUID
    full_name: str
    job_title: str | None
    open_tasks: int
    late_tasks: int


class UnitWork(BaseModel):
    to_approve: list[WorkItem]
    to_allocate: list[WorkItem]
    late: list[WorkItem]
    people: list[PersonLoad]
