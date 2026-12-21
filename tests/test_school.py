def register_user(client, email, full_name):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": full_name,
        },
    )
    assert response.status_code == 201
    return response.json()


def login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "password123"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def create_school(client, token, name="School"):
    response = client.post(
        "/api/v1/organizations",
        json={"name": name, "organization_type": "school"},
        headers=auth_header(token),
    )
    assert response.status_code == 201
    return response.json()["public_id"]


def test_rooms_can_be_created_listed_and_updated_by_school_admin(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    rooms_url = f"/api/v1/organizations/{organization_id}/school/rooms"

    created = client.post(
        rooms_url,
        json={"name": "Room 101"},
        headers=auth_header(owner_token),
    )
    assert created.status_code == 201, created.text
    room_id = created.json()["public_id"]
    assert created.json()["organization_id"] == organization_id

    listed = client.get(rooms_url, headers=auth_header(owner_token))
    assert listed.status_code == 200
    assert [room["name"] for room in listed.json()] == ["Room 101"]

    updated = client.put(
        f"{rooms_url}/{room_id}",
        json={"name": "Lecture Hall"},
        headers=auth_header(owner_token),
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Lecture Hall"

    viewer = register_user(client, "viewer@example.com", "Viewer")
    added_viewer = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": viewer["public_id"], "role": "viewer"},
        headers=auth_header(owner_token),
    )
    assert added_viewer.status_code == 201
    viewer_token = login(client, viewer["email"])

    denied = client.post(
        rooms_url,
        json={"name": "Unauthorized Room"},
        headers=auth_header(viewer_token),
    )
    assert denied.status_code == 403


def test_school_resources_are_private_and_reject_non_school_organizations(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token, "First School")
    rooms_url = f"/api/v1/organizations/{organization_id}/school/rooms"
    created = client.post(
        rooms_url,
        json={"name": "Private Room"},
        headers=auth_header(owner_token),
    )
    assert created.status_code == 201

    other_owner = register_user(client, "other@example.com", "Other Owner")
    other_token = login(client, other_owner["email"])
    create_school(client, other_token, "Second School")
    other_access = client.get(
        f"/api/v1/organizations/{organization_id}/school/rooms",
        headers=auth_header(other_token),
    )
    assert other_access.status_code == 403

    general = client.post(
        "/api/v1/organizations",
        json={"name": "General Workspace"},
        headers=auth_header(other_token),
    )
    assert general.status_code == 201
    non_school_access = client.get(
        f"/api/v1/organizations/{general.json()['public_id']}/school/rooms",
        headers=auth_header(other_token),
    )
    assert non_school_access.status_code == 404


def test_courses_require_a_school_member_as_lecturer(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    courses_url = f"/api/v1/organizations/{organization_id}/school/courses"

    lecturer = register_user(client, "lecturer@example.com", "Lecturer")
    added_lecturer = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": lecturer["public_id"], "role": "employee"},
        headers=auth_header(owner_token),
    )
    assert added_lecturer.status_code == 201

    created = client.post(
        courses_url,
        json={"name": "Biology", "lecturer_id": lecturer["public_id"]},
        headers=auth_header(owner_token),
    )
    assert created.status_code == 201, created.text
    course_id = created.json()["public_id"]
    assert created.json()["lecturer_name"] == "Lecturer"

    listed = client.get(courses_url, headers=auth_header(owner_token))
    assert listed.status_code == 200
    assert [course["name"] for course in listed.json()] == ["Biology"]

    nonmember = register_user(client, "outsider@example.com", "Outsider")
    rejected = client.post(
        courses_url,
        json={"name": "Chemistry", "lecturer_id": nonmember["public_id"]},
        headers=auth_header(owner_token),
    )
    assert rejected.status_code == 400
    assert rejected.json()["detail"] == "The lecturer must be a member of this school."

    rejected_update = client.put(
        f"{courses_url}/{course_id}",
        json={"lecturer_id": nonmember["public_id"]},
        headers=auth_header(owner_token),
    )
    assert rejected_update.status_code == 400

    blocked_removal = client.delete(
        f"/api/v1/organizations/{organization_id}/members/{lecturer['public_id']}",
        headers=auth_header(owner_token),
    )
    assert blocked_removal.status_code == 400
