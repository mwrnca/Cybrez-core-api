import logging
from datetime import datetime, timedelta
from uuid import UUID

import pytest

from app.config.settings import settings
from app.models.notification import Notification
from app.models.notification_delivery_log import NotificationDeliveryLog
from app.models.user import User
from app.services import notification_service
from app.services.notification_service import NotificationService
from app.services.school_assignment_reminder_service import (
    queue_daily_school_assignment_reminders,
)
from app.services.file_storage import LocalFileStorage
from tests.test_school_assignments import (
    add_student,
    create_assignment,
    enroll,
    setup_school,
)


@pytest.fixture
def temporary_upload_storage(monkeypatch, tmp_path):
    from app.api.v1.endpoints import school_assignments

    monkeypatch.setattr(
        school_assignments,
        "storage",
        LocalFileStorage(tmp_path),
    )
    return tmp_path


def test_assignment_submission_and_feedback_notifications(
    client,
    temporary_upload_storage,
):
    owner, owner_headers, organization_id, course = setup_school(client)
    student, student_headers = add_student(
        client,
        organization_id,
        "student@example.com",
    )
    enroll(
        client,
        organization_id,
        course["public_id"],
        student["public_id"],
        owner_headers,
    )
    assignment = create_assignment(
        client,
        organization_id,
        course["public_id"],
        owner_headers,
    )
    assert assignment.status_code == 201, assignment.text
    base = f"/api/v1/organizations/{organization_id}/school"
    submission = client.post(
        f"{base}/assignments/{assignment.json()['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("report.txt", b"Lab results", "text/plain")},
        headers=student_headers,
    )
    assert submission.status_code == 201, submission.text
    feedback = client.patch(
        f"{base}/submissions/{submission.json()['public_id']}/feedback",
        json={"feedback": "Clear analysis.", "grade": 88},
        headers=owner_headers,
    )
    assert feedback.status_code == 200, feedback.text

    notifications = client.get(
        "/api/v1/notifications/",
        headers=student_headers,
    )
    assert notifications.status_code == 200
    assert {
        notification["type"] for notification in notifications.json()
    } >= {
        "school_assignment",
        "school_submission_receipt",
        "school_submission_feedback",
    }


def test_daily_school_assignment_due_reminders_are_idempotent_and_enrolled_only(
    client,
    db,
):
    owner, owner_headers, organization_id, course = setup_school(client)
    student, _ = add_student(
        client,
        organization_id,
        "student@example.com",
    )
    enroll(
        client,
        organization_id,
        course["public_id"],
        student["public_id"],
        owner_headers,
    )
    other_student, _ = add_student(
        client,
        organization_id,
        "not-enrolled@example.com",
    )
    local_now = datetime.now().astimezone()
    due_at = local_now + timedelta(hours=1)
    assignment = create_assignment(
        client,
        organization_id,
        course["public_id"],
        owner_headers,
        due_at=due_at,
    )
    assert assignment.status_code == 201, assignment.text

    created = queue_daily_school_assignment_reminders(
        db,
        today=local_now.date(),
    )
    assert created == 1
    assert (
        queue_daily_school_assignment_reminders(
            db,
            today=local_now.date(),
        )
        == 0
    )
    due_notifications = (
        db.query(Notification)
        .filter(Notification.type == "school_assignment_due")
        .all()
    )
    assert [notification.user_id for notification in due_notifications] == [
        db.query(User)
        .filter(User.public_id == UUID(student["public_id"]))
        .one()
        .id
    ]
    assert (
        db.query(User)
        .filter(User.public_id == UUID(other_student["public_id"]))
        .one()
        .id
        not in [notification.user_id for notification in due_notifications]
    )


def test_optional_email_uses_configured_smtp_and_logs_delivery_status(
    client,
    db,
    monkeypatch,
):
    from app.models.notification_preference import NotificationPreference

    setup_school(client)
    owner = db.query(User).filter(User.email == "owner@example.com").one()
    db.add(NotificationPreference(user_id=owner.id, email_enabled=True))
    db.commit()
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_PORT", 2525)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "mailer")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "test-password")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "noreply@example.test")
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)

    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, context):
            sent["tls"] = context is not None

        def login(self, username, password):
            sent["login"] = (username, password)

        def send_message(self, email):
            sent["email"] = email
            return {}

    monkeypatch.setattr(notification_service.smtplib, "SMTP", FakeSMTP)
    notification = NotificationService.create(
        db,
        owner,
        "Assignment notice",
        "A new assignment is available.",
        type="school_assignment",
    )
    assert notification is not None
    assert sent["connection"] == ("smtp.example.test", 2525, 10)
    assert sent["tls"] is True
    assert sent["login"] == ("mailer", "test-password")
    assert sent["email"]["To"] == owner.email
    log = (
        db.query(NotificationDeliveryLog)
        .filter(
            NotificationDeliveryLog.notification_id == notification.id,
            NotificationDeliveryLog.channel == "email",
        )
        .one()
    )
    assert log.status == "sent"
    assert log.error_message is None


def test_development_email_is_logged_without_smtp(
    client,
    caplog,
    db,
    monkeypatch,
):
    from app.models.notification_preference import NotificationPreference

    user, _, _, _ = setup_school(client)
    user = db.query(User).filter(User.email == user["email"]).one()
    db.add(NotificationPreference(user_id=user.id, email_enabled=True))
    db.commit()
    monkeypatch.setattr(settings, "DEBUG", True)
    caplog.set_level(logging.INFO)

    def smtp_must_not_run(*args, **kwargs):
        raise AssertionError("Development mode must not connect to SMTP.")

    monkeypatch.setattr(notification_service.smtplib, "SMTP", smtp_must_not_run)
    notification = NotificationService.create(
        db,
        user,
        "Development email",
        "Printed to the application log.",
        type="school_assignment",
    )
    assert notification is not None
    assert "Printed to the application log." in caplog.text
    log = (
        db.query(NotificationDeliveryLog)
        .filter(
            NotificationDeliveryLog.notification_id == notification.id,
            NotificationDeliveryLog.channel == "email",
        )
        .one()
    )
    assert log.status == "development_logged"


def test_missing_smtp_configuration_is_recorded_as_failed(
    client,
    caplog,
    db,
    monkeypatch,
):
    from app.models.notification_preference import NotificationPreference

    registered, _, _, _ = setup_school(client)
    user = db.query(User).filter(User.email == registered["email"]).one()
    db.add(NotificationPreference(user_id=user.id, email_enabled=True))
    db.commit()
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", None)

    notification = NotificationService.create(
        db,
        user,
        "SMTP error test",
        "No email should be reported as sent.",
        type="school_assignment",
    )
    assert notification is not None
    log = (
        db.query(NotificationDeliveryLog)
        .filter(
            NotificationDeliveryLog.notification_id == notification.id,
            NotificationDeliveryLog.channel == "email",
        )
        .one()
    )
    assert log.status == "failed"
    assert "SMTP_HOST" in log.error_message
    assert "Email delivery failed" in caplog.text
