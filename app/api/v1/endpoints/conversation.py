from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationResponse,
    ConversationStart,
    DirectMessageResponse,
    MessageCreate,
)
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/messages/conversations", tags=["Direct Messages"])


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ConversationService.list_for_user(db, current_user)


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def start_conversation(
    data: ConversationStart,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ConversationService.start(
            db,
            current_user,
            data.service_offering_id,
            data.body,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/{public_id}/messages", response_model=list[DirectMessageResponse])
def get_messages(
    public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ConversationService.get_messages(db, current_user, public_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.post(
    "/{public_id}/messages",
    response_model=DirectMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    public_id: UUID,
    data: MessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ConversationService.send(db, current_user, public_id, data.body)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))