from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Position = Literal["head", "deputy", "member"]
JobTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class OrganizationUnitMemberAdd(BaseModel):
    user_id: UUID
    position: Position = "member"
    job_title: JobTitle | None = None


class OrganizationUnitMemberUpdate(BaseModel):
    position: Position | None = None
    job_title: JobTitle | None = None
    is_main: Literal[True] | None = None


class OrganizationUnitMemberResponse(BaseModel):
    public_id: UUID
    user_id: UUID
    user_full_name: str
    user_email: str
    position: Position
    job_title: str | None
    is_main: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MyUnit(BaseModel):
    unit_id: UUID
    name: str
    position: Position
    job_title: str | None
    is_main: bool


class MyUnitAccess(BaseModel):
    """What the website needs to know to show the right buttons."""

    is_admin: bool
    organization_wide: bool
    managed_unit_ids: list[UUID]
    # What the departments they lead do, such as "dispatch" or "registry".
    functions: list[str] = []
    units: list[MyUnit]


class UnplacedMember(BaseModel):
    user_id: UUID
    user_full_name: str
    user_email: str
    role: str
