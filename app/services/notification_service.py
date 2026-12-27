import logging
import smtplib
import ssl
from email.message import EmailMessage
from uuid import UUID

from sqlalchemy.orm import Session

from app.config.settings import settings
from app.models.notification import Notification
from app.models.notification_delivery_log import NotificationDeliveryLog
from app.models.notification_preference import NotificationPreference
from app.models.user import User
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.notification_repository import NotificationRepository


logger = logging.getLogger(__name__)


class NotificationService:
    DEFAULT_PREFERENCES = {
        "due_reminders": True,
        "overdue_reminders": True,
        "task_assignments": True,
        "invitations": True,
        "class_changes": True,
        "school_assignments": True,
        "assignment_due_reminders": True,
        "submission_receipts": True,
        "submission_feedback": True,
        "email_enabled": False,
        "push_enabled": False,
    }

    TYPE_PREFERENCE = {
        "task_due": "due_reminders",
        "task_overdue": "overdue_reminders",
        "task_assignment": "task_assignments",
        "task_to_allocate": "task_assignments",
        "task_review": "task_assignments",
        "task_reviewed": "task_assignments",
        "invitation": "invitations",
        "class_change": "class_changes",
        "school_assignment": "school_assignments",
        "school_assignment_due": "assignment_due_reminders",
        "school_submission_receipt": "submission_receipts",
        "school_submission_feedback": "submission_feedback",
    }

    @staticmethod
    def _send_email(user: User, title: str, message: str) -> tuple[str, str | None]:
        if settings.DEBUG:
            logger.info(
                "Development email to=%s subject=%s\n%s",
                user.email,
                title,
                message,
            )
            return "development_logged", None

        if not settings.SMTP_HOST or not settings.SMTP_FROM_EMAIL:
            error = "SMTP_HOST and SMTP_FROM_EMAIL must be configured for email delivery."
            logger.error("Email delivery failed for %s: %s", user.email, error)
            return "failed", error

        email = EmailMessage()
        email["From"] = settings.SMTP_FROM_EMAIL
        email["To"] = user.email
        email["Subject"] = title
        email.set_content(message)
        try:
            with smtplib.SMTP(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS,
            ) as smtp:
                if settings.SMTP_USE_TLS:
                    smtp.starttls(context=ssl.create_default_context())
                if settings.SMTP_USERNAME:
                    smtp.login(
                        settings.SMTP_USERNAME,
                        settings.SMTP_PASSWORD or "",
                    )
                refused = smtp.send_message(email)
        except (OSError, smtplib.SMTPException) as error:
            logger.exception("Email delivery failed for %s", user.email)
            return "failed", str(error)[:2000]

        if refused:
            error = f"SMTP refused recipients: {', '.join(refused)}"
            logger.error("Email delivery failed for %s: %s", user.email, error)
            return "failed", error[:2000]
        return "sent", None

    @staticmethod
    def get_preferences(db: Session, user: User) -> dict[str, bool]:
        preference = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user.id)
            .first()
        )
        if preference is None:
            return dict(NotificationService.DEFAULT_PREFERENCES)
        return {
            key: getattr(preference, key)
            for key in NotificationService.DEFAULT_PREFERENCES
        }

    @staticmethod
    def update_preferences(
        db: Session,
        user: User,
        updates: dict[str, bool],
    ) -> dict[str, bool]:
        preference = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user.id)
            .first()
        )
        if preference is None:
            preference = NotificationPreference(user_id=user.id)
            db.add(preference)
        for key, value in updates.items():
            setattr(preference, key, value)
        db.commit()
        db.refresh(preference)
        return NotificationService.get_preferences(db, user)

    @staticmethod
    def _response_data(db: Session, notification: Notification):
        reference_id = notification.reference_id
        invitation_accepted = None
        if notification.type == "invitation" and reference_id:
            invitation = None
            try:
                invitation_id = UUID(reference_id)
            except ValueError:
                invitation_id = None

            if invitation_id is not None:
                invitation = InvitationRepository.get_by_public_id(
                    db,
                    invitation_id,
                )
            if invitation is None:
                invitation = InvitationRepository.get_by_token(
                    db,
                    reference_id,
                )
            reference_id = (
                str(invitation.public_id)
                if invitation is not None
                else None
            )
            invitation_accepted = (
                invitation.accepted
                if invitation is not None
                else None
            )

        return {
            "public_id": notification.public_id,
            "user_public_id": notification.user_public_id,
            "title": notification.title,
            "message": notification.message,
            "type": notification.type,
            "reference_id": reference_id,
            "invitation_accepted": invitation_accepted,
            "is_read": notification.is_read,
            "created_at": notification.created_at,
        }

    @staticmethod
    def create(
        db: Session,
        user: User,
        title: str,
        message: str,
        type: str | None = None,
        reference_id: str | None = None,
    ):
        preferences = NotificationService.get_preferences(db, user)
        preference_key = NotificationService.TYPE_PREFERENCE.get(type)
        if preference_key is not None and not preferences[preference_key]:
            return None

        notification = Notification(
            user_id=user.id,
            title=title,
            message=message,
            type=type,
            reference_id=reference_id,
        )
        notification = NotificationRepository.create(db, notification)
        channels = [
            channel
            for channel, enabled in (
                ("email", preferences["email_enabled"]),
                ("push", preferences["push_enabled"]),
            )
            if enabled
        ]
        if channels:
            delivery_logs = []
            for channel in channels:
                status = "stub_logged"
                error_message = None
                if channel == "email":
                    status, error_message = NotificationService._send_email(
                        user,
                        title,
                        message,
                    )
                delivery_logs.append(
                    NotificationDeliveryLog(
                        notification_id=notification.id,
                        channel=channel,
                        status=status,
                        error_message=error_message,
                    )
                )
            db.add_all(delivery_logs)
            db.commit()
            db.refresh(notification)
        return notification

    @staticmethod
    def get_for_user(db: Session, user_id: int):
        return [
            NotificationService._response_data(db, notification)
            for notification in NotificationRepository.get_for_user(db, user_id)
        ]

    @staticmethod
    def get_unread_for_user(db: Session, user_id: int):
        return [
            NotificationService._response_data(db, notification)
            for notification in NotificationRepository.get_unread_for_user(
                db,
                user_id,
            )
        ]

    @staticmethod
    def mark_as_read(db: Session, notification: Notification):
        notification = NotificationRepository.mark_as_read(db, notification)
        return NotificationService._response_data(db, notification)

    @staticmethod
    def mark_all_as_read(db: Session, user_id: int):
        return [
            NotificationService._response_data(db, notification)
            for notification in NotificationRepository.mark_all_as_read(db, user_id)
        ]

    @staticmethod
    def delete(db: Session, notification: Notification):
        NotificationRepository.delete(db, notification)