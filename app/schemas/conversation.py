from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ConversationStart(BaseModel):
    service_offering_id: UUID
    body: str = Field(min_length=1, max_length=4000)


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class DirectMessageResponse(BaseModel):
    public_id: UUID
    sender_user_id: UUID
    sender_name: str
    body: str
    created_at: datetime


class ConversationResponse(BaseModel):
    public_id: UUID
    service_offering_id: UUID | None
    service_title: str
    organization_id: UUID | None = None
    other_user_id: UUID
    other_user_name: str
    last_message: str
    updated_at: datetime
