from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from app.models.enums import OrganizationType

class OrganizationBase(BaseModel):
    name: str = Field(max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    logo_url: str | None = Field(default=None, max_length=500)
    is_directory_visible: bool = False
    organization_type: OrganizationType = OrganizationType.GENERAL


class OrganizationCreate(OrganizationBase):
    pass


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    logo_url: str | None = Field(default=None, max_length=500)
    is_directory_visible: bool | None = None
    organization_type: OrganizationType | None = None
    school_level: Literal["higher", "basic"] | None = None


class OrganizationResponse(OrganizationBase):
    public_id: UUID
    owner_id: UUID
    school_level: str | None = None

    slug: str

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)