from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
)

from app.core.roles import Roles
from app.schemas.organization_unit_membership import JobTitle, Position


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str = Roles.EMPLOYEE
    unit_id: UUID | None = None
    position: Position = "member"
    job_title: JobTitle | None = None


class InvitationResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    email: EmailStr
    role: str
    unit_id: UUID | None
    unit_name: str | None
    position: Position
    job_title: str | None
    invited_by_name: str | None
    accepted: bool
    expires_at: datetime
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
    )


class InvitationAccepted(InvitationResponse):
    # False when the department could not be given. An admin has been told.
    placed: bool


class InvitationPreview(BaseModel):
    """What someone with the link may see before they sign in."""

    organization_name: str
    unit_name: str | None
    position: Position
    job_title: str | None
    role: str
    invited_by_name: str | None
    accepted: bool
    expired: bool


class InvitationLinkResponse(BaseModel):
    acceptance_url: str
