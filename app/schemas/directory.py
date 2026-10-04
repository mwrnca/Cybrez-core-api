from uuid import UUID

from pydantic import BaseModel


class DirectoryOrganization(BaseModel):
    public_id: UUID
    name: str
    description: str | None = None
    logo_url: str | None = None
    role: str


class DirectoryPerson(BaseModel):
    public_id: UUID
    full_name: str
    organizations: list[DirectoryOrganization]


class DirectoryService(BaseModel):
    public_id: UUID
    title: str
    category: str
    summary: str
    details: str
    rate_description: str | None = None
    persona_public_id: UUID
    provider_name: str
    provider_slug: str
    provider_type: str
    provider_user_id: UUID


class DirectoryOrganizationCard(BaseModel):
    public_id: UUID
    name: str
    description: str | None = None
    logo_url: str | None = None


class DirectoryResponse(BaseModel):
    services: list[DirectoryService]
    organizations: list[DirectoryOrganizationCard]