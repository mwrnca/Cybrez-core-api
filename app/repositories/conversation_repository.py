from uuid import UUID

from sqlalchemy import exists, or_
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.direct_message import DirectMessage
from app.models.membership import Membership
from app.models.organization import Organization


def _still_allowed(user_id: UUID):
    """Chats inside an organization close for people who are not members."""
    return or_(
        Conversation.organization_id.is_(None),
        exists().where(
            Membership.organization_id == Conversation.organization_id,
            Membership.user_id == user_id,
            Organization.public_id == Conversation.organization_id,
            Organization.deleted_at.is_(None),
        ),
    )


class ConversationRepository:
    @staticmethod
    def get_for_user(db: Session, public_id: UUID, user_id: UUID) -> Conversation | None:
        return (
            db.query(Conversation)
            .filter(
                Conversation.public_id == public_id,
                (Conversation.requester_user_id == user_id)
                | (Conversation.provider_user_id == user_id),
                _still_allowed(user_id),
            )
            .first()
        )

    @staticmethod
    def list_for_user(db: Session, user_id: UUID) -> list[Conversation]:
        return (
            db.query(Conversation)
            .filter(
                (Conversation.requester_user_id == user_id)
                | (Conversation.provider_user_id == user_id),
                _still_allowed(user_id),
            )
            .order_by(Conversation.updated_at.desc())
            .all()
        )

    @staticmethod
    def get_messages(db: Session, conversation_id: int) -> list[DirectMessage]:
        return (
            db.query(DirectMessage)
            .filter(DirectMessage.conversation_id == conversation_id)
            .order_by(DirectMessage.created_at.asc(), DirectMessage.id.asc())
            .all()
        )