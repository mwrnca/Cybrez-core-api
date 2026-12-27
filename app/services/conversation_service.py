from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.direct_message import DirectMessage
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.service_offering import ServiceOffering
from app.models.user import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.service_offering_repository import ServiceOfferingRepository
from app.services.notification_service import NotificationService


class ConversationService:
    @staticmethod
    def _summary(db: Session, conversation: Conversation, current_user: User) -> dict:
        other_id = (
            conversation.provider_user_id
            if conversation.requester_user_id == current_user.public_id
            else conversation.requester_user_id
        )
        other_user = db.query(User).filter(User.public_id == other_id).first()
        offering = None
        if conversation.service_offering_id is not None:
            offering = (
                db.query(ServiceOffering)
                .filter(ServiceOffering.id == conversation.service_offering_id)
                .first()
            )
        last_message = (
            db.query(DirectMessage)
            .filter(DirectMessage.conversation_id == conversation.id)
            .order_by(DirectMessage.created_at.desc(), DirectMessage.id.desc())
            .first()
        )
        title = offering.title if offering else "Direct message"
        if conversation.organization_id is not None:
            title = (
                db.query(Organization.name)
                .filter(Organization.public_id == conversation.organization_id)
                .scalar()
            )
        return {
            "public_id": conversation.public_id,
            "service_offering_id": offering.public_id if offering else None,
            "service_title": title,
            "organization_id": conversation.organization_id,
            "other_user_id": other_user.public_id,
            "other_user_name": other_user.full_name,
            "last_message": last_message.body,
            "updated_at": conversation.updated_at,
        }

    @staticmethod
    def _notify_member(
        db: Session, conversation: Conversation, sender: User
    ) -> None:
        """Tell the other member once, not again for every unread message."""
        if conversation.organization_id is None:
            return
        other_id = (
            conversation.provider_user_id
            if conversation.requester_user_id == sender.public_id
            else conversation.requester_user_id
        )
        recipient = db.query(User).filter(User.public_id == other_id).first()
        already_told = (
            db.query(Notification.id)
            .filter(
                Notification.user_id == recipient.id,
                Notification.type == "direct_message",
                Notification.reference_id == str(conversation.public_id),
                Notification.is_read.is_(False),
            )
            .first()
        )
        if already_told is None:
            NotificationService.create(
                db,
                recipient,
                title=f"New message from {sender.full_name}"[:255],
                message="Open Messages to read it.",
                type="direct_message",
                reference_id=str(conversation.public_id),
            )

    @staticmethod
    def _message_response(db: Session, message: DirectMessage) -> dict:
        sender = db.query(User).filter(User.public_id == message.sender_user_id).first()
        return {
            "public_id": message.public_id,
            "sender_user_id": sender.public_id,
            "sender_name": sender.full_name,
            "body": message.body,
            "created_at": message.created_at,
        }

    @staticmethod
    def start(
        db: Session,
        requester: User,
        service_public_id: UUID,
        body: str,
    ) -> dict:
        offering = ServiceOfferingRepository.get_public(db, service_public_id)
        if offering is None:
            raise ValueError("Service offering is not available")
        if offering.provider_user_id == requester.public_id:
            raise ValueError("You cannot message yourself about your service")

        conversation = (
            db.query(Conversation)
            .filter(
                Conversation.service_offering_id == offering.id,
                Conversation.requester_user_id == requester.public_id,
            )
            .first()
        )
        if conversation is None:
            conversation = Conversation(
                service_offering_id=offering.id,
                requester_user_id=requester.public_id,
                provider_user_id=offering.provider_user_id,
            )
            db.add(conversation)
            db.flush()

        message = DirectMessage(
            conversation_id=conversation.id,
            sender_user_id=requester.public_id,
            body=body.strip(),
        )
        conversation.updated_at = datetime.now(timezone.utc)
        db.add(message)
        db.commit()
        db.refresh(conversation)
        return ConversationService._summary(db, conversation, requester)

    @staticmethod
    def list_for_user(db: Session, current_user: User) -> list[dict]:
        return [
            ConversationService._summary(db, conversation, current_user)
            for conversation in ConversationRepository.list_for_user(
                db,
                current_user.public_id,
            )
        ]

    @staticmethod
    def get_messages(
        db: Session,
        current_user: User,
        public_id: UUID,
    ) -> list[dict]:
        conversation = ConversationRepository.get_for_user(
            db,
            public_id,
            current_user.public_id,
        )
        if conversation is None:
            raise ValueError("Conversation not found")
        return [
            ConversationService._message_response(db, message)
            for message in ConversationRepository.get_messages(db, conversation.id)
        ]

    @staticmethod
    def send(
        db: Session,
        current_user: User,
        public_id: UUID,
        body: str,
    ) -> dict:
        conversation = ConversationRepository.get_for_user(
            db,
            public_id,
            current_user.public_id,
        )
        if conversation is None:
            raise ValueError("Conversation not found")
        if not body.strip():
            raise ValueError("Message cannot be empty")
        if conversation.organization_id is not None and (
            db.query(Membership)
            .filter(
                Membership.organization_id == conversation.organization_id,
                Membership.user_id.in_(
                    [conversation.requester_user_id, conversation.provider_user_id]
                ),
            )
            .count()
            < 2
        ):
            raise ValueError("This person is no longer a member of the organization")

        message = DirectMessage(
            conversation_id=conversation.id,
            sender_user_id=current_user.public_id,
            body=body.strip(),
        )
        conversation.updated_at = datetime.now(timezone.utc)
        db.add(message)
        db.commit()
        db.refresh(message)
        ConversationService._notify_member(db, conversation, current_user)
        return ConversationService._message_response(db, message)

    @staticmethod
    def start_direct_message(
        db: Session,
        sender: User,
        recipient: User,
        body: str,
        organization_id: UUID | None = None,
    ) -> dict:
        if sender.public_id == recipient.public_id:
            raise ValueError("You cannot send a direct message to yourself")
        if not body.strip():
            raise ValueError("Message cannot be empty")

        conversation = (
            db.query(Conversation)
            .filter(
                Conversation.service_offering_id.is_(None),
                Conversation.organization_id == organization_id,
                (
                    (
                        Conversation.requester_user_id == sender.public_id
                    )
                    & (
                        Conversation.provider_user_id == recipient.public_id
                    )
                )
                | (
                    (
                        Conversation.requester_user_id == recipient.public_id
                    )
                    & (
                        Conversation.provider_user_id == sender.public_id
                    )
                ),
            )
            .first()
        )
        if conversation is None:
            conversation = Conversation(
                service_offering_id=None,
                organization_id=organization_id,
                requester_user_id=sender.public_id,
                provider_user_id=recipient.public_id,
            )
            db.add(conversation)
            db.flush()

        message = DirectMessage(
            conversation_id=conversation.id,
            sender_user_id=sender.public_id,
            body=body.strip(),
        )
        conversation.updated_at = datetime.now(timezone.utc)
        db.add(message)
        db.commit()
        db.refresh(conversation)
        ConversationService._notify_member(db, conversation, sender)
        return ConversationService._summary(db, conversation, sender)