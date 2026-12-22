from app.core.roles import Roles
from app.models.activity_log import ActivityLog
from app.models.organization import Organization
from app.models.task import Task
from app.services.activity_log_service import ActivityLogService


def get_token(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@example.com",
            "password": "password123",
            "full_name": "Owner",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        data={
            "username": "owner@example.com",
            "password": "password123",
        },
    )

    assert response.status_code == 200
    return response.json()["access_token"]


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def organization_payload(
    name="Cybrez",
    slug="cybrez",
    description="Testing organization",
):
    return {
        "name": name,
        "slug": slug,
        "description": description,
    }


def create_test_user(client, email, full_name):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": full_name,
        },
    )

    assert response.status_code == 201

    user = response.json()

    response = client.post(
        "/api/v1/auth/login",
        data={
            "username": email,
            "password": "password123",
        },
    )

    assert response.status_code == 200

    return user, response.json()["access_token"]


def add_organization_member(
    client,
    owner_token,
    organization_public_id,
    user_public_id,
    role,
):
    response = client.post(
        f"/api/v1/organizations/{organization_public_id}/members",
        json={
            "user_id": user_public_id,
            "role": role,
        },
        headers=auth_header(owner_token),
    )

    assert response.status_code in (200, 201)


def create_review_task(
    client,
    owner_token,
    organization_public_id,
    project_public_id,
    assignee_id,
    reviewer_id,
):
    response = client.post(
        f"/api/v1/projects/{project_public_id}/tasks",
        json={
            "title": "Reviewable Task",
            "description": "Task requiring review",
            "status": "todo",
            "priority": "medium",
            "assignee_id": assignee_id,
            "reviewer_id": reviewer_id,
            "due_date": None,
        },
        headers=auth_header(owner_token),
    )

    assert response.status_code == 201
    return response.json()


def create_organization(client, token):
    response = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    return response.json()


def create_project(client, token, organization_public_id):
    response = client.post(
        f"/api/v1/projects/{organization_public_id}",
        json={
            "name": "Test Project",
            "description": "Project for task tests",
        },
        headers=auth_header(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def task_payload():
    return {
        "title": "Test Task",
        "description": "Task description",
        "status": "todo",
        "priority": "medium",
        "assignee_id": None,
        "due_date": None,
    }


def test_create_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201

    data = response.json()

    assert data["title"] == "Test Task"
    assert data["description"] == "Task description"
    assert data["status"] == "todo"
    assert data["priority"] == "medium"
    assert data["project_public_id"] == project["public_id"]


def test_tasks_cannot_be_assigned_to_non_members(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])
    outsider, _ = create_test_user(client, "outsider@example.com", "Outsider")

    unassigned_task = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )
    assert unassigned_task.status_code == 201

    assignment_payload = {
        **task_payload(),
        "assignee_id": outsider["public_id"],
    }
    create_response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=assignment_payload,
        headers=auth_header(token),
    )
    assert create_response.status_code == 400
    assert create_response.json()["detail"] == (
        "Assignee is not a member of this organization"
    )

    update_response = client.put(
        f"/api/v1/tasks/{unassigned_task.json()['public_id']}",
        json=assignment_payload,
        headers=auth_header(token),
    )
    assert update_response.status_code == 400
    assert update_response.json()["detail"] == (
        "Assignee is not a member of this organization"
    )


def test_task_creation_logs_activity(client, db):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = db.query(Task).filter_by(public_id=response.json()["public_id"]).one()
    activity = db.query(ActivityLog).filter_by(
        target_type="task",
        target_id=task.id,
        action="task_created",
    ).one()

    assert activity.organization_id == task.project.organization.id
    assert activity.user_id is not None


def test_task_workspace_returns_task_activity(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])

    created = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )
    task = created.json()

    updated = client.put(
        f"/api/v1/tasks/{task['public_id']}",
        json={**task_payload(), "title": "Updated task"},
        headers=auth_header(token),
    )
    assert updated.status_code == 200

    response = client.get(
        f"/api/v1/tasks/{task['public_id']}/workspace",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    activity = response.json()["activity"]
    assert [item["action"] for item in activity] == [
        "task_updated",
        "task_created",
    ]
    assert all(item["target_public_id"] == task["public_id"] for item in activity)
    assert all("target_id" not in item for item in activity)


def test_get_my_tasks_returns_tasks_assigned_to_current_user(client):
    owner_token = get_token(client)
    organization = create_organization(client, owner_token)
    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )
    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )
    project = create_project(client, owner_token, organization["public_id"])
    owner_response = client.get(
        "/api/v1/users/me",
        headers=auth_header(owner_token),
    )
    assert owner_response.status_code == 200
    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        owner_response.json()["public_id"],
    )

    response = client.get(
        "/api/v1/tasks/me",
        headers=auth_header(employee_token),
    )

    assert response.status_code == 200
    assert [item["public_id"] for item in response.json()] == [
        task["public_id"]
    ]


def test_task_permissions_cover_all_five_membership_roles(client):
    owner_token = get_token(client)
    organization = create_organization(client, owner_token)
    role_tokens = {"owner": owner_token}
    member_ids = {}

    for role in (Roles.ADMIN, Roles.MANAGER, Roles.EMPLOYEE, Roles.VIEWER):
        member, token = create_test_user(
            client,
            f"{role}@example.com",
            role.title(),
        )
        add_organization_member(
            client,
            owner_token,
            organization["public_id"],
            member["public_id"],
            role,
        )
        role_tokens[role] = token
        member_ids[role] = member["public_id"]

    project = create_project(client, owner_token, organization["public_id"])
    tasks_url = f"/api/v1/projects/{project['public_id']}/tasks"

    def create_task(title, assignee_id=None):
        response = client.post(
            tasks_url,
            json={
                **task_payload(),
                "title": title,
                "assignee_id": assignee_id,
            },
            headers=auth_header(owner_token),
        )
        assert response.status_code == 201, response.text
        return response.json()

    shared_task = create_task("Shared task")
    employee_task = create_task(
        "Employee task",
        member_ids[Roles.EMPLOYEE],
    )
    viewer_task = create_task("Viewer task", member_ids[Roles.VIEWER])
    all_task_ids = {
        shared_task["public_id"],
        employee_task["public_id"],
        viewer_task["public_id"],
    }

    for role, token in role_tokens.items():
        response = client.get(tasks_url, headers=auth_header(token))
        assert response.status_code == 200
        visible_ids = {task["public_id"] for task in response.json()}
        expected_ids = (
            all_task_ids
            if role in {"owner", Roles.ADMIN, Roles.MANAGER}
            else {
                employee_task["public_id"]
                if role == Roles.EMPLOYEE
                else viewer_task["public_id"]
            }
        )
        assert visible_ids == expected_ids

    for role, token in role_tokens.items():
        response = client.post(
            tasks_url,
            json={**task_payload(), "title": f"Created by {role}"},
            headers=auth_header(token),
        )
        expected_status = (
            201
            if role in {"owner", Roles.ADMIN, Roles.MANAGER}
            else 403
        )
        assert response.status_code == expected_status, response.text

    for role, token in role_tokens.items():
        response = client.put(
            f"/api/v1/tasks/{shared_task['public_id']}",
            json={**task_payload(), "title": f"Updated by {role}"},
            headers=auth_header(token),
        )
        expected_status = (
            200
            if role in {"owner", Roles.ADMIN, Roles.MANAGER}
            else 403
        )
        assert response.status_code == expected_status, response.text

    for role, token in role_tokens.items():
        delete_target = create_task(f"Delete target for {role}")
        response = client.delete(
            f"{tasks_url}/{delete_target['public_id']}",
            headers=auth_header(token),
        )
        expected_status = 204 if role in {"owner", Roles.ADMIN} else 403
        assert response.status_code == expected_status, response.text

    for role, own_task, other_task in (
        (Roles.EMPLOYEE, employee_task, viewer_task),
        (Roles.VIEWER, viewer_task, employee_task),
    ):
        own_response = client.get(
            f"/api/v1/tasks/{own_task['public_id']}",
            headers=auth_header(role_tokens[role]),
        )
        other_response = client.get(
            f"/api/v1/tasks/{other_task['public_id']}",
            headers=auth_header(role_tokens[role]),
        )
        assert own_response.status_code == 200
        assert other_response.status_code == 404


def test_task_workspace_activity_is_isolated_by_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])
    task_responses = [
        client.post(
            f"/api/v1/projects/{project['public_id']}/tasks",
            json={**task_payload(), "title": f"Task {index}"},
            headers=auth_header(token),
        )
        for index in range(2)
    ]
    first_task, second_task = [response.json() for response in task_responses]

    response = client.get(
        f"/api/v1/tasks/{first_task['public_id']}/workspace",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    activity = response.json()["activity"]
    assert len(activity) == 1
    assert activity[0]["target_public_id"] == first_task["public_id"]
    assert activity[0]["target_public_id"] != second_task["public_id"]


def test_task_workspace_activity_is_isolated_by_organization(client, db):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(client, token, organization["public_id"])
    created = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )
    task_public_id = created.json()["public_id"]

    other_organization_response = client.post(
        "/api/v1/organizations",
        json=organization_payload(
            name="Other organization",
            slug="other-organization",
        ),
        headers=auth_header(token),
    )
    assert other_organization_response.status_code == 201
    other_organization = other_organization_response.json()
    other_organization_record = db.query(Organization).filter_by(
        public_id=other_organization["public_id"],
    ).one()
    task_record = db.query(Task).filter_by(public_id=task_public_id).one()
    ActivityLogService.log(
        db=db,
        organization_id=other_organization_record.id,
        user_id=None,
        action="foreign_organization_activity",
        target_type="task",
        target_id=task_record.id,
        description="Must not appear in this workspace",
    )

    response = client.get(
        f"/api/v1/tasks/{task_public_id}/workspace",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert [item["action"] for item in response.json()["activity"]] == [
        "task_created",
    ]


def test_list_tasks(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201

    response = client.get(
        f"/api/v1/projects/{project['public_id']}/tasks",
        headers=auth_header(token),
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["title"] == "Test Task"


def test_get_task_as_viewer(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.get(
        f"/api/v1/tasks/{task['public_id']}",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["public_id"] == task["public_id"]


def test_update_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.put(
        f"/api/v1/tasks/{task['public_id']}",
        json={
            "title": "Updated Task",
            "description": "Updated description",
            "status": "in_progress",
            "priority": "high",
            "assignee_id": None,
            "due_date": None,
        },
        headers=auth_header(token),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["title"] == "Updated Task"
    assert data["description"] == "Updated description"
    assert data["status"] == "in_progress"
    assert data["priority"] == "high"


def test_delete_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.delete(
        f"/api/v1/projects/{project['public_id']}/tasks/{task['public_id']}",
        headers=auth_header(token),
    )

    assert response.status_code in (200, 204)

    response = client.get(
        f"/api/v1/tasks/{task['public_id']}",
        headers=auth_header(token),
    )

    assert response.status_code == 404


def test_invalid_project_task_creation(client):
    token = get_token(client)
    organization = create_organization(client, token)

    response = client.post(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 404


def test_nonexistent_task(client):
    token = get_token(client)

    response = client.get(
        "/api/v1/tasks/00000000-0000-0000-0000-000000000000",
        headers=auth_header(token),
    )

    assert response.status_code == 404


def test_restore_deleted_task(client, db):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.delete(
        f"/api/v1/projects/{project['public_id']}/tasks/{task['public_id']}",
        headers=auth_header(token),
    )

    assert response.status_code in (200, 204)

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/restore",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    restored_task = db.query(Task).filter_by(
        public_id=task["public_id"],
    ).one()
    assert restored_task.deleted_at is None


def test_archive_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/archive",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["is_archived"] is True


def test_unarchive_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/archive",
        headers=auth_header(token),
    )

    assert response.status_code == 200

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/unarchive",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["is_archived"] is False


def test_unarchive_active_task(client):
    token = get_token(client)
    organization = create_organization(client, token)
    project = create_project(
        client,
        token,
        organization["public_id"],
    )

    response = client.post(
        f"/api/v1/projects/{project['public_id']}/tasks",
        json=task_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    task = response.json()

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/unarchive",
        headers=auth_header(token),
    )

    assert response.status_code == 400


def test_assignee_can_submit_result(client):
    owner_token = get_token(client)

    organization = create_organization(client, owner_token)

    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )

    manager, manager_token = create_test_user(
        client,
        "manager@example.com",
        "Manager",
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        manager["public_id"],
        Roles.MANAGER,
    )

    project = create_project(
        client,
        owner_token,
        organization["public_id"],
    )

    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        manager["public_id"],
    )

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/submit",
        json={
            "result": "Completed the assigned work.",
        },
        headers=auth_header(employee_token),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "review"
    assert data["result"] == "Completed the assigned work."
    assert data["submitted_at"] is not None


def test_non_assignee_cannot_submit_result(client):
    owner_token = get_token(client)

    organization = create_organization(client, owner_token)

    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )

    other_employee, other_token = create_test_user(
        client,
        "other@example.com",
        "Other Employee",
    )

    manager, manager_token = create_test_user(
        client,
        "manager@example.com",
        "Manager",
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        other_employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        manager["public_id"],
        Roles.MANAGER,
    )

    project = create_project(
        client,
        owner_token,
        organization["public_id"],
    )

    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        manager["public_id"],
    )

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/submit",
        json={
            "result": "Unauthorized submission.",
        },
        headers=auth_header(other_token),
    )

    assert response.status_code == 400


def test_reviewer_can_approve_submitted_result(client):
    owner_token = get_token(client)

    organization = create_organization(client, owner_token)

    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )

    manager, manager_token = create_test_user(
        client,
        "manager@example.com",
        "Manager",
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        manager["public_id"],
        Roles.MANAGER,
    )

    project = create_project(
        client,
        owner_token,
        organization["public_id"],
    )

    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        manager["public_id"],
    )

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/submit",
        json={
            "result": "Completed work for review.",
        },
        headers=auth_header(employee_token),
    )

    assert response.status_code == 200

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/approve",
        headers=auth_header(manager_token),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "done"
    assert data["reviewed_at"] is not None
def test_non_reviewer_cannot_approve(client):
    owner_token = get_token(client)

    organization = create_organization(client, owner_token)

    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )

    reviewer, reviewer_token = create_test_user(
        client,
        "reviewer@example.com",
        "Reviewer",
    )

    other_manager, other_manager_token = create_test_user(
        client,
        "other-manager@example.com",
        "Other Manager",
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        reviewer["public_id"],
        Roles.MANAGER,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        other_manager["public_id"],
        Roles.MANAGER,
    )

    project = create_project(
        client,
        owner_token,
        organization["public_id"],
    )

    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        reviewer["public_id"],
    )

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/submit",
        json={
            "result": "Completed work.",
        },
        headers=auth_header(employee_token),
    )

    assert response.status_code == 200

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/approve",
        headers=auth_header(other_manager_token),
    )

    assert response.status_code == 400


def test_reviewer_can_return_task_for_changes(client):
    owner_token = get_token(client)

    organization = create_organization(client, owner_token)

    employee, employee_token = create_test_user(
        client,
        "employee@example.com",
        "Employee",
    )

    manager, manager_token = create_test_user(
        client,
        "manager@example.com",
        "Manager",
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        employee["public_id"],
        Roles.EMPLOYEE,
    )

    add_organization_member(
        client,
        owner_token,
        organization["public_id"],
        manager["public_id"],
        Roles.MANAGER,
    )

    project = create_project(
        client,
        owner_token,
        organization["public_id"],
    )

    task = create_review_task(
        client,
        owner_token,
        organization["public_id"],
        project["public_id"],
        employee["public_id"],
        manager["public_id"],
    )

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/submit",
        json={
            "result": "Initial result.",
        },
        headers=auth_header(employee_token),
    )

    assert response.status_code == 200

    response = client.post(
        f"/api/v1/tasks/{task['public_id']}/return",
        json={
            "feedback": "Please correct the missing information.",
        },
        headers=auth_header(manager_token),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "in_progress"
    assert data["reviewer_feedback"] == (
        "Please correct the missing information."
    )
    assert data["reviewed_at"] is not None

