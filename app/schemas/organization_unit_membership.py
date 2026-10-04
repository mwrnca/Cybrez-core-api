from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class OrganizationUnitMemberAdd(BaseModel):
    user_id: UUID


class OrganizationUnitMemberResponse(BaseModel):
    public_id: UUID
    user_id: UUID
    user_full_name: str
    user_email: str
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
    )

