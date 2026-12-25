from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.models.notification import Notification
from app.models.user import User


def register_and_login(client, email, full_name):
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": full_name,
        },
    )
    assert registered.status_code == 201, registered.text
    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "password123"},
    )
    assert response.status_code == 200, response.text
    return registered.json(), response.json()["access_token"]


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def create_organization(client, token, name, organization_type="general"):
    response = client.post(
        "/api/v1/organizations",
        json={"name": name, "organization_type": organization_type},
        headers=headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_project(client, token, organization_id, name):
    response = client.post(
        f"/api/v1/projects/{organization_id}",
        json={"name": name, "description": "My Day test"},
        headers=headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_task(client, token, project_id, title, assignee_id, due_date, status="todo"):
    response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={
            "title": title,
            "description": None,
            "status": status,
            "priority": "medium",
            "assignee_id": assignee_id,
            "due_date": due_date.isoformat(),
        },
        headers=headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_my_day_shows_assigned_due_tasks_classes_and_unread_notifications(client, db):
    user, token = register_and_login(client, "lecturer@example.com", "Lecturer")
    organization = create_organization(
        client,
        token,
        "Campus",
        organization_type="school",
    )
    project = create_project(
        client,
        token,
        organization["public_id"],
        "Planning",
    )
    now = datetime.now(timezone.utc)
    overdue = create_task(
        client,
        token,
        project["public_id"],
        "Overdue preparation",
        user["public_id"],
        now - timedelta(days=1),
    )
    due_today = create_task(
        client,
        token,
        project["public_id"],
        "Today's preparation",
        user["public_id"],
        now,
    )
    create_task(
        client,
        token,
        project["public_id"],
        "Completed task",
        user["public_id"],
        now,
        status="done",
    )

    room_response = client.post(
        f"/api/v1/organizations/{organization['public_id']}/school/rooms",
        json={"name": "Room 1"},
        headers=headers(token),
    )
    assert room_response.status_code == 201, room_response.text
    course_response = client.post(
        f"/api/v1/organizations/{organization['public_id']}/school/courses",
        json={"name": "Mathematics", "lecturer_id": user["public_id"]},
        headers=headers(token),
    )
    assert course_response.status_code == 201, course_response.text
    schedule_response = client.post(
        f"/api/v1/organizations/{organization['public_id']}/school/schedules",
        json={
            "course_id": course_response.json()["public_id"],
            "room_id": room_response.json()["public_id"],
            "weekday": datetime.now().astimezone().weekday(),
            "start_time": "09:00:00",
            "end_time": "10:00:00",
        },
        headers=headers(token),
    )
    assert schedule_response.status_code == 201, schedule_response.text

    db_user = (
        db.query(User)
        .filter(User.public_id == UUID(user["public_id"]))
        .one()
    )
    db.add(
        Notification(
            user_id=db_user.id,
            title="New notice",
            message="A local test notification",
        )
    )
    db.add(
        Notification(
            user_id=db_user.id,
            title="Already read",
            message="This should not appear in My Day.",
            is_read=True,
        )
    )
    db.commit()

    response = client.get("/api/v1/dashboard/my-day", headers=headers(token))
    assert response.status_code == 200, response.text
    data = response.json()
    assert [task["public_id"] for task in data["overdue_tasks"]] == [
        overdue["public_id"]
    ]
    assert [task["public_id"] for task in data["tasks_due_today"]] == [
        due_today["public_id"]
    ]
    assert [item["course_name"] for item in data["classes_today"]] == [
        "Mathematics"
    ]
    notification_types = {
        item["type"] for item in data["unread_notifications"]
    }
    assert {"class_change", None}.issubset(notification_types)
    assert any(
        item["title"] == "New notice"
        for item in data["unread_notifications"]
    )


def test_my_day_does_not_expose_another_organizations_data(client):
    user, token = register_and_login(client, "member@example.com", "Member")
    organization = create_organization(client, token, "Member organization")
    project = create_project(
        client,
        token,
        organization["public_id"],
        "Member project",
    )
    own_task = create_task(
        client,
        token,
        project["public_id"],
        "My task",
        user["public_id"],
        datetime.now(timezone.utc),
    )

    foreign_user, foreign_token = register_and_login(
        client,
        "foreign@example.com",
        "Foreign owner",
    )
    foreign_org = create_organization(
        client,
        foreign_token,
        "Private school",
        organization_type="school",
    )
    foreign_project = create_project(
        client,
        foreign_token,
        foreign_org["public_id"],
        "Private project",
    )
    create_task(
        client,
        foreign_token,
        foreign_project["public_id"],
        "Private task",
        foreign_user["public_id"],
        datetime.now(timezone.utc),
    )
    room_response = client.post(
        f"/api/v1/organizations/{foreign_org['public_id']}/school/rooms",
        json={"name": "Private classroom"},
        headers=headers(foreign_token),
    )
    assert room_response.status_code == 201, room_response.text
    course_response = client.post(
        f"/api/v1/organizations/{foreign_org['public_id']}/school/courses",
        json={"name": "Private course", "lecturer_id": foreign_user["public_id"]},
        headers=headers(foreign_token),
    )
    assert course_response.status_code == 201, course_response.text
    schedule_response = client.post(
        f"/api/v1/organizations/{foreign_org['public_id']}/school/schedules",
        json={
            "course_id": course_response.json()["public_id"],
            "room_id": room_response.json()["public_id"],
            "weekday": datetime.now().astimezone().weekday(),
            "start_time": "09:00:00",
            "end_time": "10:00:00",
        },
        headers=headers(foreign_token),
    )
    assert schedule_response.status_code == 201, schedule_response.text

    response = client.get("/api/v1/dashboard/my-day", headers=headers(token))
    assert response.status_code == 200, response.text
    task_ids = {
        task["public_id"]
        for task in response.json()["tasks_due_today"]
        + response.json()["overdue_tasks"]
    }
    assert task_ids == {own_task["public_id"]}
    assert "Private task" not in str(response.json())
    assert response.json()["classes_today"] == []
