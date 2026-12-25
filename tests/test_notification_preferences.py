from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.models.notification import Notification
from app.models.notification_delivery_log import NotificationDeliveryLog
from app.models.task import Task
from app.models.user import User
from app.services.notification_service import NotificationService
from app.services.task_reminder_service import queue_daily_task_reminders
from tests.test_tasks import (
    auth_header,
    create_organization,
    create_project,
    create_test_user,
    task_payload,
    get_token,
)


def test_notification_preferences_are_private_per_account_across_organizations(
    client,
):
    owner_token = get_token(client)
    create_organization(client, owner_token)
    other_user, other_token = create_test_user(
        client,
        "other-owner@example.com",
        "Other Owner",
    )
    other_org = client.post(
        "/api/v1/organizations",
        json={
            "name": "Other workspace",
            "slug": "other-workspace",
            "description": "Separate account for preference privacy.",
        },
        headers=auth_header(other_token),
    )
    assert other_org.status_code == 201, other_org.text

    preferences_url = "/api/v1/notifications/preferences"
    initial = client.get(
        preferences_url,
        headers=auth_header(owner_token),
    )
    assert initial.status_code == 200
    assert initial.json()["due_reminders"] is True
    assert initial.json()["email_enabled"] is False

    updated = client.patch(
        preferences_url,
        json={
            "due_reminders": False,
            "email_enabled": True,
            "push_enabled": True,
        },
        headers=auth_header(owner_token),
    )
    assert updated.status_code == 200
    assert updated.json()["due_reminders"] is False

    other_preferences = client.get(
        preferences_url,
        headers=auth_header(other_token),
    )
    assert other_preferences.status_code == 200
    assert other_preferences.json()["due_reminders"] is True
    assert other_preferences.json()["email_enabled"] is False

    cannot_target_another_account = client.patch(
        preferences_url,
        json={"user_id": other_user["public_id"], "invitations": False},
        headers=auth_header(owner_token),
    )
    assert cannot_target_another_account.status_code == 422
    null_value = client.patch(
        preferences_url,
        json={"due_reminders": None},
        headers=auth_header(owner_token),
    )
    assert null_value.status_code == 422


def test_preferences_control_reminders_and_delivery_channels(
    client,
    db,
    monkeypatch,
):
    from app.config.settings import settings

    monkeypatch.setattr(settings, "DEBUG", True)
    token = get_token(client)
    user = db.query(User).filter(User.email == "owner@example.com").one()
    NotificationService.update_preferences(
        db,
        user,
        {
            "due_reminders": False,
            "task_assignments": False,
            "class_changes": False,
            "email_enabled": True,
            "push_enabled": True,
        },
    )

    suppressed = NotificationService.create(
        db,
        user,
        "Due reminder",
        "This reminder is disabled.",
        type="task_due",
    )
    assert suppressed is None
    assert NotificationService.create(
        db,
        user,
        "Assignment",
        "This assignment is disabled.",
        type="task_assignment",
    ) is None
    assert NotificationService.create(
        db,
        user,
        "Class change",
        "This class change is disabled.",
        type="class_change",
    ) is None

    created = NotificationService.create(
        db,
        user,
        "Invitation update",
        "A local invitation update.",
        type="invitation",
    )
    assert created is not None
    logs = (
        db.query(NotificationDeliveryLog)
        .filter(NotificationDeliveryLog.notification_id == created.id)
        .order_by(NotificationDeliveryLog.channel)
        .all()
    )
    assert [(entry.channel, entry.status) for entry in logs] == [
        ("email", "development_logged"),
        ("push", "stub_logged"),
    ]


def test_daily_due_and_overdue_reminders_are_idempotent_and_member_scoped(
    client,
    db,
):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])
    now = datetime.now(timezone.utc)
    task_ids = []
    for title, due_date in (
        ("Due today", now),
        ("Overdue", now - timedelta(days=1)),
    ):
        response = client.post(
            f"/api/v1/projects/{project['public_id']}/tasks",
            json={
                **task_payload(),
                "title": title,
                "assignee_id": str(
                    db.query(User)
                    .filter(User.email == "owner@example.com")
                    .one()
                    .public_id
                ),
                "due_date": due_date.isoformat(),
            },
            headers=auth_header(token),
        )
        assert response.status_code == 201, response.text
        task_ids.append(response.json()["public_id"])

    created = queue_daily_task_reminders(db)
    assert created == 2
    assert queue_daily_task_reminders(db) == 0

    reminders = (
        db.query(Notification)
        .filter(Notification.reference_id.like("%:%"))
        .order_by(Notification.type)
        .all()
    )
    assert {reminder.type for reminder in reminders} == {
        "task_due",
        "task_overdue",
    }
    assert len({reminder.reference_id for reminder in reminders}) == 2

    foreign_user, foreign_token = create_test_user(
        client,
        "foreign-owner@example.com",
        "Foreign Owner",
    )
    foreign_org_response = client.post(
        "/api/v1/organizations",
        json={
            "name": "Foreign workspace",
            "slug": "foreign-workspace",
            "description": "Separate test workspace.",
        },
        headers=auth_header(foreign_token),
    )
    assert foreign_org_response.status_code == 201, foreign_org_response.text
    foreign_org = foreign_org_response.json()
    foreign_project = create_project(
        client,
        foreign_token,
        foreign_org["public_id"],
    )
    foreign_task = client.post(
        f"/api/v1/projects/{foreign_project['public_id']}/tasks",
        json={
            **task_payload(),
            "title": "Foreign due today",
            "assignee_id": foreign_user["public_id"],
            "due_date": now.isoformat(),
        },
        headers=auth_header(foreign_token),
    )
    assert foreign_task.status_code == 201
    assert queue_daily_task_reminders(db) == 1
    assert (
        db.query(Task).filter(Task.public_id == UUID(task_ids[0])).count()
        == 1
    )
    assert db.query(User).filter(User.email == "owner@example.com").one().id == (
        reminders[0].user_id
    )
