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


def create_room(client, token, organization_id, name):
    response = client.post(
        f"/api/v1/organizations/{organization_id}/school/rooms",
        json={"name": name},
        headers=auth_header(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_course(client, token, organization_id, name, lecturer_id):
    response = client.post(
        f"/api/v1/organizations/{organization_id}/school/courses",
        json={"name": name, "lecturer_id": lecturer_id},
        headers=auth_header(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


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


def test_school_admin_can_invite_a_student_by_direct_message(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    student = register_user(client, "student@example.com", "Student")
    outsider = register_user(client, "outsider@example.com", "Outsider")

    invite = client.post(
        f"/api/v1/organizations/{organization_id}/school/invitations/direct-message",
        json={"email": student["email"]},
        headers=auth_header(owner_token),
    )
    assert invite.status_code == 201, invite.text
    result = invite.json()
    assert result["acceptance_url"].startswith("http")

    student_token = login(client, student["email"])
    conversation_url = (
        f"/api/v1/messages/conversations/{result['conversation_id']}/messages"
    )
    messages = client.get(
        conversation_url,
        headers=auth_header(student_token),
    )
    assert messages.status_code == 200
    assert "Accept the invitation:" in messages.json()[0]["body"]
    conversations = client.get(
        "/api/v1/messages/conversations",
        headers=auth_header(student_token),
    )
    assert conversations.status_code == 200
    direct_conversation = conversations.json()[0]
    assert direct_conversation["service_offering_id"] is None
    assert direct_conversation["service_title"] == "Direct message"

    invitation_token = result["acceptance_url"].rsplit("/", 1)[-1]
    accepted = client.post(
        f"/api/v1/invitations/accept/{invitation_token}",
        headers=auth_header(student_token),
    )
    assert accepted.status_code == 200, accepted.text
    member_list = client.get(
        f"/api/v1/organizations/{organization_id}/members",
        headers=auth_header(student_token),
    )
    assert member_list.status_code == 200
    assert any(member["role"] == "student" for member in member_list.json())

    outsider_token = login(client, outsider["email"])
    denied = client.get(
        conversation_url,
        headers=auth_header(outsider_token),
    )
    assert denied.status_code == 404


def test_school_student_link_invitation_can_be_created_before_account(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)

    invite = client.post(
        f"/api/v1/invitations/{organization_id}/invite",
        json={"email": "new.student@example.com", "role": "student"},
        headers=auth_header(owner_token),
    )
    assert invite.status_code == 200, invite.text
    invitation_link = client.get(
        f"/api/v1/invitations/{invite.json()['public_id']}/link",
        headers=auth_header(owner_token),
    )
    assert invitation_link.status_code == 200

    student = register_user(client, "new.student@example.com", "New Student")
    student_token = login(client, student["email"])
    token = invitation_link.json()["acceptance_url"].rsplit("/", 1)[-1]
    accepted = client.post(
        f"/api/v1/invitations/accept/{token}",
        headers=auth_header(student_token),
    )
    assert accepted.status_code == 200, accepted.text


def test_school_student_cannot_invite_other_students_by_direct_message(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    student = register_user(client, "student@example.com", "Student")
    added_student = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": student["public_id"], "role": "student"},
        headers=auth_header(owner_token),
    )
    assert added_student.status_code == 201
    student_token = login(client, student["email"])

    denied = client.post(
        f"/api/v1/organizations/{organization_id}/school/invitations/direct-message",
        json={"email": "someone@example.com"},
        headers=auth_header(student_token),
    )
    assert denied.status_code == 403


def test_schedules_block_room_and_lecturer_clashes(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    room_one = create_room(client, owner_token, organization_id, "Room 1")
    room_two = create_room(client, owner_token, organization_id, "Room 2")
    course_one = create_course(
        client, owner_token, organization_id, "Course 1", owner["public_id"]
    )
    course_two = create_course(
        client, owner_token, organization_id, "Course 2", owner["public_id"]
    )
    schedules_url = f"/api/v1/organizations/{organization_id}/school/schedules"

    first = client.post(
        schedules_url,
        json={
            "course_id": course_one["public_id"],
            "room_id": room_one["public_id"],
            "weekday": 1,
            "start_time": "09:00",
            "end_time": "10:00",
        },
        headers=auth_header(owner_token),
    )
    assert first.status_code == 201, first.text
    schedule_id = first.json()["public_id"]
    assert first.json()["course_name"] == "Course 1"
    assert first.json()["room_name"] == "Room 1"

    room_clash = client.post(
        schedules_url,
        json={
            "course_id": course_two["public_id"],
            "room_id": room_one["public_id"],
            "weekday": 1,
            "start_time": "09:30",
            "end_time": "10:30",
        },
        headers=auth_header(owner_token),
    )
    assert room_clash.status_code == 409
    assert "room" in room_clash.json()["detail"].lower()

    lecturer_clash = client.post(
        schedules_url,
        json={
            "course_id": course_two["public_id"],
            "room_id": room_two["public_id"],
            "weekday": 1,
            "start_time": "09:30",
            "end_time": "10:30",
        },
        headers=auth_header(owner_token),
    )
    assert lecturer_clash.status_code == 409
    assert "lecturer" in lecturer_clash.json()["detail"].lower()

    adjacent = client.post(
        schedules_url,
        json={
            "course_id": course_two["public_id"],
            "room_id": room_two["public_id"],
            "weekday": 1,
            "start_time": "10:00",
            "end_time": "11:00",
        },
        headers=auth_header(owner_token),
    )
    assert adjacent.status_code == 201, adjacent.text

    update_clash = client.put(
        f"{schedules_url}/{schedule_id}",
        json={"start_time": "09:30", "end_time": "10:30"},
        headers=auth_header(owner_token),
    )
    assert update_clash.status_code == 409

    moved = client.put(
        f"{schedules_url}/{schedule_id}",
        json={"weekday": 3},
        headers=auth_header(owner_token),
    )
    assert moved.status_code == 200
    assert moved.json()["weekday"] == 3

    listed = client.get(schedules_url, headers=auth_header(owner_token))
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    invalid_range = client.post(
        schedules_url,
        json={
            "course_id": course_one["public_id"],
            "room_id": room_one["public_id"],
            "weekday": 1,
            "start_time": "12:00",
            "end_time": "12:00",
        },
        headers=auth_header(owner_token),
    )
    assert invalid_range.status_code == 422


def test_changing_a_course_lecturer_cannot_create_a_clash(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    other_lecturer = register_user(client, "lecturer@example.com", "Lecturer")
    added_member = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": other_lecturer["public_id"], "role": "employee"},
        headers=auth_header(owner_token),
    )
    assert added_member.status_code == 201

    room_one = create_room(client, owner_token, organization_id, "Room 1")
    room_two = create_room(client, owner_token, organization_id, "Room 2")
    owner_course = create_course(
        client, owner_token, organization_id, "Owner Course", owner["public_id"]
    )
    other_course = create_course(
        client,
        owner_token,
        organization_id,
        "Other Course",
        other_lecturer["public_id"],
    )
    schedules_url = f"/api/v1/organizations/{organization_id}/school/schedules"
    for course, room in ((owner_course, room_one), (other_course, room_two)):
        scheduled = client.post(
            schedules_url,
            json={
                "course_id": course["public_id"],
                "room_id": room["public_id"],
                "weekday": 2,
                "start_time": "13:00",
                "end_time": "14:00",
            },
            headers=auth_header(owner_token),
        )
        assert scheduled.status_code == 201, scheduled.text

    response = client.put(
        f"/api/v1/organizations/{organization_id}/school/courses/{other_course['public_id']}",
        json={"lecturer_id": owner["public_id"]},
        headers=auth_header(owner_token),
    )
    assert response.status_code == 409


def test_lecturers_only_receive_their_own_schedules(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    lecturer = register_user(client, "lecturer@example.com", "Lecturer")
    added_member = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": lecturer["public_id"], "role": "employee"},
        headers=auth_header(owner_token),
    )
    assert added_member.status_code == 201
    lecturer_token = login(client, lecturer["email"])

    rooms = [
        create_room(client, owner_token, organization_id, "Room 1"),
        create_room(client, owner_token, organization_id, "Room 2"),
    ]
    courses = [
        create_course(client, owner_token, organization_id, "Owner Course", owner["public_id"]),
        create_course(
            client,
            owner_token,
            organization_id,
            "Lecturer Course",
            lecturer["public_id"],
        ),
    ]
    schedules_url = f"/api/v1/organizations/{organization_id}/school/schedules"
    for index, (course, room) in enumerate(zip(courses, rooms)):
        scheduled = client.post(
            schedules_url,
            json={
                "course_id": course["public_id"],
                "room_id": room["public_id"],
                "weekday": index,
                "start_time": "09:00",
                "end_time": "10:00",
            },
            headers=auth_header(owner_token),
        )
        assert scheduled.status_code == 201, scheduled.text

    admin_list = client.get(
        schedules_url,
        headers=auth_header(owner_token),
    )
    assert admin_list.status_code == 200
    assert len(admin_list.json()) == 2

    lecturer_list = client.get(
        schedules_url,
        headers=auth_header(lecturer_token),
    )
    assert lecturer_list.status_code == 200
    assert len(lecturer_list.json()) == 1
    assert lecturer_list.json()[0]["course_name"] == "Lecturer Course"


def test_students_only_see_enrolled_courses_and_schedules(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    student = register_user(client, "student@example.com", "Student")
    added_student = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": student["public_id"], "role": "student"},
        headers=auth_header(owner_token),
    )
    assert added_student.status_code == 201
    student_token = login(client, student["email"])

    rooms = [
        create_room(client, owner_token, organization_id, "Room 1"),
        create_room(client, owner_token, organization_id, "Room 2"),
    ]
    courses = [
        create_course(client, owner_token, organization_id, "Enrolled Course", owner["public_id"]),
        create_course(client, owner_token, organization_id, "Other Course", owner["public_id"]),
    ]
    schedules_url = f"/api/v1/organizations/{organization_id}/school/schedules"
    for weekday, (course, room) in enumerate(zip(courses, rooms)):
        scheduled = client.post(
            schedules_url,
            json={
                "course_id": course["public_id"],
                "room_id": room["public_id"],
                "weekday": weekday,
                "start_time": "09:00",
                "end_time": "10:00",
            },
            headers=auth_header(owner_token),
        )
        assert scheduled.status_code == 201, scheduled.text

    enrollment_url = (
        f"/api/v1/organizations/{organization_id}/school/courses/"
        f"{courses[0]['public_id']}/students"
    )
    enrolled = client.post(
        enrollment_url,
        json={"student_id": student["public_id"]},
        headers=auth_header(owner_token),
    )
    assert enrolled.status_code == 201, enrolled.text
    assert enrolled.json()["course_id"] == courses[0]["public_id"]

    course_list = client.get(
        f"/api/v1/organizations/{organization_id}/school/courses",
        headers=auth_header(student_token),
    )
    assert course_list.status_code == 200
    assert [course["name"] for course in course_list.json()] == ["Enrolled Course"]
    member_list = client.get(
        f"/api/v1/organizations/{organization_id}/members",
        headers=auth_header(student_token),
    )
    assert member_list.status_code == 200
    assert [member["user_id"] for member in member_list.json()] == [
        student["public_id"]
    ]

    schedule_list = client.get(
        schedules_url,
        headers=auth_header(student_token),
    )
    assert schedule_list.status_code == 200
    assert [item["course_name"] for item in schedule_list.json()] == [
        "Enrolled Course"
    ]

    duplicate = client.post(
        enrollment_url,
        json={"student_id": student["public_id"]},
        headers=auth_header(owner_token),
    )
    assert duplicate.status_code == 409


def test_students_cannot_manage_school_resources_or_enroll_others(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    student = register_user(client, "student@example.com", "Student")
    added_student = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": student["public_id"], "role": "student"},
        headers=auth_header(owner_token),
    )
    assert added_student.status_code == 201
    student_token = login(client, student["email"])

    denied_room = client.post(
        f"/api/v1/organizations/{organization_id}/school/rooms",
        json={"name": "Unauthorized"},
        headers=auth_header(student_token),
    )
    assert denied_room.status_code == 403

    course = create_course(
        client, owner_token, organization_id, "Course", owner["public_id"]
    )
    denied_enrollment = client.post(
        f"/api/v1/organizations/{organization_id}/school/courses/"
        f"{course['public_id']}/students",
        json={"student_id": student["public_id"]},
        headers=auth_header(student_token),
    )
    assert denied_enrollment.status_code == 403


def test_admins_admit_students_and_ordinary_lecturers_do_not(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    lecturer = register_user(client, "lecturer@example.com", "Lecturer")
    added_lecturer = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": lecturer["public_id"], "role": "employee"},
        headers=auth_header(owner_token),
    )
    assert added_lecturer.status_code == 201
    lecturer_token = login(client, lecturer["email"])
    student = register_user(client, "student@example.com", "Student")

    invitation = client.post(
        f"/api/v1/invitations/{organization_id}/invite",
        json={"email": student["email"], "role": "student"},
        headers=auth_header(lecturer_token),
    )
    assert invitation.status_code == 403, invitation.text
    invitation = client.post(
        f"/api/v1/invitations/{organization_id}/invite",
        json={"email": student["email"], "role": "student"},
        headers=auth_header(owner_token),
    )
    assert invitation.status_code == 200, invitation.text
    link_url = f"/api/v1/invitations/{invitation.json()['public_id']}/link"
    assert (
        client.get(link_url, headers=auth_header(lecturer_token)).status_code == 403
    )
    link = client.get(link_url, headers=auth_header(owner_token))
    assert link.status_code == 200, link.text
    token = link.json()["acceptance_url"].rsplit("/", 1)[-1]

    accepted = client.post(
        f"/api/v1/invitations/accept/{token}",
        headers=auth_header(login(client, student["email"])),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["role"] == "student"


def test_school_events_can_be_managed_by_admins_and_read_by_members(client):
    owner = register_user(client, "owner@example.com", "Owner")
    owner_token = login(client, owner["email"])
    organization_id = create_school(client, owner_token)
    events_url = f"/api/v1/organizations/{organization_id}/school/events"
    created = client.post(
        events_url,
        json={
            "title": "Open Day",
            "event_date": "2026-10-14",
            "event_time": "14:30",
            "place": "Main Hall",
        },
        headers=auth_header(owner_token),
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["public_id"]
    assert created.json()["title"] == "Open Day"
    assert created.json()["place"] == "Main Hall"

    viewer = register_user(client, "viewer@example.com", "Viewer")
    added_viewer = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": viewer["public_id"], "role": "viewer"},
        headers=auth_header(owner_token),
    )
    assert added_viewer.status_code == 201
    viewer_token = login(client, viewer["email"])

    listed = client.get(events_url, headers=auth_header(viewer_token))
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    denied = client.post(
        events_url,
        json={
            "title": "Unauthorized Event",
            "event_date": "2026-10-15",
            "event_time": "15:00",
            "place": "Library",
        },
        headers=auth_header(viewer_token),
    )
    assert denied.status_code == 403

    updated = client.put(
        f"{events_url}/{event_id}",
        json={
            "title": "Updated Open Day",
            "event_date": "2026-10-16",
            "event_time": "15:30",
            "place": "Auditorium",
        },
        headers=auth_header(owner_token),
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated Open Day"
    assert updated.json()["event_date"] == "2026-10-16"
    assert updated.json()["event_time"].startswith("15:30")
    assert updated.json()["place"] == "Auditorium"
