from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrganizationUnitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    parent_unit_id: UUID | None = None


class OrganizationUnitUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    parent_unit_id: UUID | None = None


class OrganizationUnitResponse(BaseModel):
    public_id: UUID
    organization_id: UUID
    parent_unit_id: UUID | None = Field(
        default=None,
        validation_alias="parent_public_id",
    )
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)