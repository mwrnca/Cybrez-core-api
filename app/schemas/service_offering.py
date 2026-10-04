from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ServiceOfferingCreate(BaseModel):
    persona_public_id: UUID
    title: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    summary: str = Field(min_length=10, max_length=400)
    details: str = Field(min_length=20, max_length=10000)
    rate_description: str | None = Field(default=None, max_length=160)
    is_published: bool = False


class ServiceOfferingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    category: str | None = Field(default=None, min_length=2, max_length=80)
    summary: str | None = Field(default=None, min_length=10, max_length=400)
    details: str | None = Field(default=None, min_length=20, max_length=10000)
    rate_description: str | None = Field(default=None, max_length=160)
    is_published: bool | None = None


class ServiceOfferingResponse(BaseModel):
    public_id: UUID
    persona_public_id: UUID
    provider_user_id: UUID
    provider_name: str
    provider_slug: str
    provider_type: str
    title: str
    category: str
    summary: str
    details: str
    rate_description: str | None
    is_published: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)