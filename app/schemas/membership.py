from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
)

from app.core.roles import Roles
from app.schemas.organization_unit_membership import JobTitle, Position


class MembershipBase(BaseModel):
    role: str = Roles.VIEWER


class MembershipCreate(MembershipBase):
    user_id: UUID
    unit_id: UUID | None = None
    position: Position = "member"
    job_title: JobTitle | None = None


class MembershipRoleUpdate(BaseModel):
    role: str


class MembershipResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    user_id: UUID
    user_email: str
    user_full_name: str
    role: str
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
    )