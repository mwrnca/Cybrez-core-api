from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

UnitName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
UnitKind = Literal["school", "department", "class", "branch", "team"]

# What a department does. Phase 7 connects some of these to a module.
UnitFunction = Literal[
    "registry",
    "front_office",
    "housekeeping",
    "food_beverage",
    "kitchen",
    "dispatch",
    "fleet",
]
SchoolLevel = Literal["higher", "basic"]


class OrganizationUnitCreate(BaseModel):
    name: UnitName
    description: str | None = Field(default=None, max_length=2000)
    parent_unit_id: UUID | None = None
    kind: UnitKind = "department"
    function: UnitFunction | None = None


class OrganizationUnitUpdate(BaseModel):
    name: UnitName | None = None
    description: str | None = Field(default=None, max_length=2000)
    parent_unit_id: UUID | None = None
    kind: UnitKind | None = None
    function: UnitFunction | None = None


class OrganizationUnitSetupItem(BaseModel):
    name: UnitName
    description: str | None = Field(default=None, max_length=2000)
    kind: UnitKind = "department"
    function: UnitFunction | None = None
    children: list["OrganizationUnitSetupItem"] = Field(default=[], max_length=50)


class OrganizationUnitSetup(BaseModel):
    units: list[OrganizationUnitSetupItem] = Field(min_length=1, max_length=50)
    school_level: SchoolLevel | None = None


class UnitLeader(BaseModel):
    user_id: UUID
    full_name: str
    job_title: str | None


class OrganizationUnitResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    parent_unit_id: UUID | None = None
    name: str
    description: str | None
    kind: UnitKind
    function: str | None
    head: UnitLeader | None
    deputies: list[UnitLeader]
    member_count: int
    # What the person who asks may do here.
    can_manage: bool
    can_appoint: bool
    created_at: datetime
    updated_at: datetime
