"""Who can do what, and keeping organizations apart.

Roles from strongest to weakest: owner, admin, manager, employee, viewer,
student.
"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.api.v1.endpoints import school_assignments
from app.core.role_hierarchy import ROLE_HIERARCHY
from app.models.invitation import Invitation
from app.services.file_storage import LocalFileStorage

API = "/api/v1"
ROLES = ["owner", "admin", "manager", "employee", "viewer", "student"]
pytestmark = pytest.mark.usefixtures("many_accounts")


@pytest.fixture(autouse=True)
def private_uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(school_assignments, "storage", LocalFileStorage(tmp_path))


def ok(response, status=(200, 201)):
    assert response.status_code in status, response.text
    return response.json()


def make_user(client, name):
    email = f"{name}@example.com"
    user = ok(
        client.post(
            f"{API}/auth/register",
            json={"email": email, "password": "password123", "full_name": name},
        )
    )
    token = ok(
        client.post(
            f"{API}/auth/login",
            data={"username": email, "password": "password123"},
        )
    )["access_token"]
    return {
        "id": user["public_id"],
        "email": email,
        "headers": {"Authorization": f"Bearer {token}"},
    }


def make_school(client, prefix=""):
    """A school with one member per role."""
    users = {"owner": make_user(client, f"{prefix}owner")}
    owner = users["owner"]["headers"]
    school = ok(
        client.post(
            f"{API}/organizations",
            json={"name": f"{prefix}school", "organization_type": "school"},
            headers=owner,
        )
    )
    org = f"{API}/organizations/{school['public_id']}"
    for role in ROLES[1:]:
        users[role] = make_user(client, f"{prefix}{role}")
        ok(
            client.post(
                f"{org}/members",
                json={"user_id": users[role]["id"], "role": role},
                headers=owner,
            )
        )
    return {"id": school["public_id"], "org": org, "users": users, "owner": owner}


def make_course(client, school, name="Biology", lecturer="employee"):
    return ok(
        client.post(
            f"{school['org']}/school/courses",
            json={"name": name, "lecturer_id": school["users"][lecturer]["id"]},
            headers=school["owner"],
        )
    )


def make_submission(client, school):
    """The student hands in one file. Returns every private address."""
    course = make_course(client, school)
    base = f"{school['org']}/school"
    ok(
        client.post(
            f"{base}/courses/{course['public_id']}/students",
            json={"student_id": school["users"]["student"]["id"]},
            headers=school["owner"],
        )
    )
    assignment = ok(
        client.post(
            f"{base}/courses/{course['public_id']}/assignments",
            json={
                "title": "Lab report",
                "instructions": "Write it.",
                "due_at": (
                    datetime.now(timezone.utc) + timedelta(days=1)
                ).isoformat(),
                "allowed_file_types": ["txt"],
                "max_file_size_bytes": 1000,
            },
            headers=school["owner"],
        )
    )["public_id"]
    submission = ok(
        client.post(
            f"{base}/assignments/{assignment}/submissions",
            data={"ai_used": "false"},
            files={"file": ("work.txt", b"private work", "text/plain")},
            headers=school["users"]["student"]["headers"],
        )
    )
    report = ok(
        client.get(
            f"{base}/assignments/{assignment}/integrity-reports",
            headers=school["owner"],
        )
    )[0]["public_id"]
    version = submission["versions"][0]["public_id"]
    return {
        "roster": f"/school/assignments/{assignment}/submissions",
        "reports": f"/school/assignments/{assignment}/integrity-reports",
        "report": f"/school/integrity-reports/{report}",
        "ai check": f"/school/integrity-reports/{report}/ai-writing-check",
        "feedback": f"/school/submissions/{submission['public_id']}/feedback",
        "file": (
            f"/school/submissions/{submission['public_id']}/versions/{version}/file"
        ),
        "mine": f"/school/assignments/{assignment}/my-submission",
        "assignments": f"/school/courses/{course['public_id']}/assignments",
        "course policy": f"/school/courses/{course['public_id']}/ai-policy",
    }


def assert_allowed(call, allowed, what):
    """Run ``call(role)`` for every role and compare with ``allowed``."""
    actual = {}
    for role in ROLES:
        status = call(role).status_code
        assert status < 500, (what, role, status)
        actual[role] = status < 400
    assert actual == {role: role in allowed for role in ROLES}, what


# --- Role hierarchy --------------------------------------------------------


def test_role_hierarchy_order():
    assert sorted(ROLE_HIERARCHY, key=ROLE_HIERARCHY.get, reverse=True) == ROLES


def test_who_can_grant_which_role(client):
    school = make_school(client)
    allowed = {
        "owner": ["admin", "manager", "employee", "viewer", "student"],
        "admin": ["admin", "manager", "employee", "viewer", "student"],
        "manager": ["manager", "employee", "viewer", "student"],
        "employee": [],
        "viewer": [],
        "student": [],
    }
    for granter in ROLES:
        for role in ROLES:
            target = make_user(client, f"target-{granter}-{role}")
            response = client.post(
                f"{school['org']}/members",
                json={"user_id": target["id"], "role": role},
                headers=school["users"][granter]["headers"],
            )
            expected = role in allowed[granter]
            assert (response.status_code == 201) == expected, (granter, role)


def test_nobody_can_change_the_owners_role(client):
    school = make_school(client)
    owner_id = school["users"]["owner"]["id"]
    for role in ROLES:
        response = client.patch(
            f"{school['org']}/members/{owner_id}",
            json={"role": "viewer"},
            headers=school["users"][role]["headers"],
        )
        assert response.status_code in {400, 403}, role
    members = ok(client.get(f"{school['org']}/members", headers=school["owner"]))
    assert {m["role"] for m in members if m["user_id"] == owner_id} == {"owner"}


# --- What each role can and cannot do --------------------------------------


def test_organization_and_project_permissions_for_all_six_roles(client):
    school = make_school(client)
    org, users, owner = school["org"], school["users"], school["owner"]
    guest = make_user(client, "guest")
    project = ok(
        client.post(
            f"{API}/projects/{school['id']}", json={"name": "Plan"}, headers=owner
        )
    )["public_id"]
    unit = ok(
        client.post(f"{org}/units", json={"name": "Science"}, headers=owner)
    )["public_id"]
    task = ok(
        client.post(
            f"{API}/projects/{project}/tasks",
            json={"title": "Task", "status": "todo", "priority": "low"},
            headers=owner,
        )
    )["public_id"]

    def call(method, url, **kwargs):
        return lambda role: client.request(
            method, url, headers=users[role]["headers"], **kwargs
        )

    everyone = ROLES
    not_students = ROLES[:5]
    managers = ROLES[:3]
    admins = ROLES[:2]
    checks = [
        ("see organization", "GET", org, None, everyone),
        ("overview", "GET", f"{org}/overview", None, not_students),
        ("activity log", "GET", f"{API}/activity-logs/{school['id']}", None, not_students),
        ("unit members", "GET", f"{org}/units/{unit}/members", None, not_students),
        (
            "list projects",
            "GET",
            f"{API}/projects/organization/{school['id']}",
            None,
            not_students,
        ),
        ("open any task", "GET", f"{API}/tasks/{task}", None, managers),
        ("comments", "GET", f"{API}/comments/task/{task}", None, ROLES[:4]),
        (
            "create project",
            "POST",
            f"{API}/projects/{school['id']}",
            {"name": "New"},
            managers,
        ),
        ("create unit", "POST", f"{org}/units", {"name": "Arts"}, admins),
        (
            "invite member",
            "POST",
            f"{API}/invitations/{school['id']}/invite",
            {"email": guest["email"], "role": "viewer", "unit_id": unit},
            ["owner"],
        ),
        ("list invitations", "GET", f"{API}/invitations/{school['id']}", None, admins),
        ("rename organization", "PUT", org, {"name": "Renamed"}, ["owner"]),
    ]
    for what, method, url, body, allowed in checks:
        assert_allowed(call(method, url, json=body), allowed, what)

    # Students get only their own row in the member list, not everyone's email.
    for role in ROLES:
        members = ok(client.get(f"{org}/members", headers=users[role]["headers"]))
        assert len(members) == (1 if role == "student" else 6), role

    outsider = make_user(client, "outsider")
    for what, method, url, body, _ in checks:
        response = client.request(method, url, json=body, headers=outsider["headers"])
        assert response.status_code >= 400, what
        assert response.status_code < 500, what


def test_school_permissions_for_all_six_roles(client):
    school = make_school(client)
    base, users = f"{school['org']}/school", school["users"]
    counter = iter(range(1000))

    def post(path, body):
        return lambda role: client.post(
            f"{base}{path}", json=body(), headers=users[role]["headers"]
        )

    admins = ROLES[:2]
    assert_allowed(
        post("/rooms", lambda: {"name": f"Room {next(counter)}"}), admins, "room"
    )
    assert_allowed(
        post(
            "/courses",
            lambda: {
                "name": f"Course {next(counter)}",
                "lecturer_id": users["employee"]["id"],
            },
        ),
        admins,
        "course",
    )
    assert_allowed(
        post(
            "/events",
            lambda: {
                "title": "Fair",
                "event_date": "2099-01-01",
                "event_time": "10:00",
                "place": "Hall",
            },
        ),
        admins,
        "event",
    )

    # The employee is this course's lecturer.
    staff = ["owner", "admin", "employee"]
    urls = make_submission(client, school)
    assert_allowed(
        post(
            urls["assignments"].removeprefix("/school"),
            lambda: {
                "title": "Essay",
                "instructions": "Write.",
                "due_at": "2099-01-01T00:00:00Z",
                "max_file_size_bytes": 10,
            },
        ),
        staff,
        "assignment",
    )

    def request(method, name, body=None):
        return lambda role: client.request(
            method,
            f"{school['org']}{urls[name]}",
            json=body,
            headers=users[role]["headers"],
        )

    assert_allowed(request("GET", "assignments"), [*staff, "student"], "assignments")
    assert_allowed(request("GET", "roster"), staff, "roster")
    assert_allowed(request("GET", "reports"), staff, "reports")
    assert_allowed(request("GET", "file"), [*staff, "student"], "file")
    assert_allowed(request("PATCH", "feedback", {"grade": 80}), staff, "grade")
    assert_allowed(
        request("PATCH", "report", {"review_status": "reviewed"}), staff, "review"
    )
    assert_allowed(
        request("PUT", "course policy", {"ai_policy": "allowed"}),
        staff,
        "course policy",
    )
    assert_allowed(request("GET", "mine"), ["student"], "own submission")


# --- Search follows the same rules -----------------------------------------


def test_search_does_not_show_hidden_records(client):
    school = make_school(client)
    users, owner = school["users"], school["owner"]
    project = ok(
        client.post(
            f"{API}/projects/{school['id']}",
            json={"name": "zebra project"},
            headers=owner,
        )
    )["public_id"]
    for title, assignee in (("zebra shared", None), ("zebra mine", "employee")):
        task = ok(
            client.post(
                f"{API}/projects/{project}/tasks",
                json={
                    "title": title,
                    "status": "todo",
                    "priority": "low",
                    "assignee_id": users[assignee]["id"] if assignee else None,
                },
                headers=owner,
            )
        )
    ok(
        client.post(
            f"{API}/comments/task/{task['public_id']}",
            json={"content": "zebra comment"},
            headers=owner,
        )
    )

    def search(role, query):
        results = ok(
            client.get(
                f"{API}/search/",
                params={"q": query},
                headers=users[role]["headers"],
            )
        )
        return {(item["type"], item["title"]) for item in results}

    project_hit = ("Project", "zebra project")
    comment_hit = ("Comment", "zebra comment")
    shared, mine = ("Task", "zebra shared"), ("Task", "zebra mine")
    expected = {
        "owner": {project_hit, comment_hit, shared, mine},
        "admin": {project_hit, comment_hit, shared, mine},
        "manager": {project_hit, comment_hit, shared, mine},
        "employee": {project_hit, comment_hit, mine},
        "viewer": {project_hit},
        "student": set(),
    }
    for role in ROLES:
        assert search(role, "zebra") == expected[role], role
        emails = search(role, "example.com")
        assert bool(emails) == (role != "student"), role


# --- Organizations stay apart ----------------------------------------------


def test_other_school_cannot_reach_submissions_files_or_reports(client):
    first = make_school(client, "a-")
    second = make_school(client, "b-")
    urls = make_submission(client, first)
    bodies = {
        "feedback": ("PATCH", {"grade": 1}),
        "report": ("PATCH", {"review_status": "dismissed"}),
        "ai check": ("POST", None),
        "course policy": ("PUT", {"ai_policy": "allowed"}),
    }
    for role in ROLES:
        headers = second["users"][role]["headers"]
        for name, path in urls.items():
            method, body = bodies.get(name, ("GET", None))
            # Asking through the first school, then through their own school.
            for org, expected in ((first["org"], 403), (second["org"], (403, 404))):
                response = client.request(
                    method, f"{org}{path}", json=body, headers=headers
                )
                assert response.status_code in (
                    expected if isinstance(expected, tuple) else (expected,)
                ), (role, name, response.status_code)
                assert "private work" not in response.text

    # Nothing was changed, and the real student can still get the file.
    student = first["users"]["student"]["headers"]
    mine = ok(client.get(f"{first['org']}{urls['mine']}", headers=student))
    assert mine["grade"] is None
    assert client.get(f"{first['org']}{urls['file']}", headers=student).content == (
        b"private work"
    )


def test_similarity_never_compares_across_schools(client):
    first = make_school(client, "a-")
    second = make_school(client, "b-")
    make_submission(client, first)
    urls = make_submission(client, second)
    # Both students handed in the same words, but in different schools.
    report = ok(
        client.get(f"{second['org']}{urls['reports']}", headers=second["owner"])
    )[0]
    assert report["similarity_percent"] == "0.00"
    assert report["matching_passages"] == []


def test_other_school_cannot_see_school_lists(client):
    first = make_school(client, "a-")
    second = make_school(client, "b-")
    make_submission(client, first)
    for path in ("rooms", "courses", "schedules", "events", "ai-policy"):
        response = client.get(
            f"{first['org']}/school/{path}", headers=second["owner"]
        )
        assert response.status_code == 403, path


# --- Accepting an invite ---------------------------------------------------


@pytest.mark.parametrize("role", ROLES[1:])
def test_accepting_an_invite_gives_exactly_the_invited_role(client, db, role):
    owner = make_user(client, "owner")
    guest = make_user(client, "guest")
    school = ok(
        client.post(
            f"{API}/organizations",
            json={"name": "School", "organization_type": "school"},
            headers=owner["headers"],
        )
    )
    org = f"{API}/organizations/{school['public_id']}"
    invitation = ok(
        client.post(
            f"{API}/invitations/{school['public_id']}/invite",
            json={"email": "Guest@example.com", "role": role},
            headers=owner["headers"],
        )
    )
    assert client.get(f"{org}/members", headers=guest["headers"]).status_code == 403

    token = (
        db.query(Invitation)
        .filter(Invitation.public_id == UUID(invitation["public_id"]))
        .one()
        .token
    )
    url = f"{API}/invitations/accept/{token}"
    assert client.post(url).status_code == 401
    ok(client.post(url, headers=guest["headers"]))
    members = ok(client.get(f"{org}/members", headers=guest["headers"]))
    assert [m["role"] for m in members if m["user_id"] == guest["id"]] == [role]


# --- Class clashes ---------------------------------------------------------


def test_room_and_lecturer_clashes_are_blocked(client):
    school = make_school(client)
    base, owner = f"{school['org']}/school", school["owner"]
    biology = make_course(client, school, "Biology", "employee")["public_id"]
    physics = make_course(client, school, "Physics", "employee")["public_id"]
    art = make_course(client, school, "Art", "manager")["public_id"]
    room_a, room_b = (
        ok(client.post(f"{base}/rooms", json={"name": name}, headers=owner))[
            "public_id"
        ]
        for name in ("A", "B")
    )

    def body(course, room, start, end, weekday=0):
        return {
            "course_id": course,
            "room_id": room,
            "weekday": weekday,
            "start_time": start,
            "end_time": end,
        }

    def book(*args, **kwargs):
        return client.post(
            f"{base}/schedules", json=body(*args, **kwargs), headers=owner
        )

    ok(book(biology, room_a, "09:00", "11:00"))
    for start, end in (
        ("09:00", "11:00"),  # the same time
        ("08:00", "09:01"),  # runs into the start
        ("10:59", "12:00"),  # begins before the end
        ("09:30", "10:00"),  # inside
        ("08:00", "12:00"),  # around
    ):
        room_clash = book(art, room_a, start, end)
        assert room_clash.status_code == 409, (start, end)
        assert "room" in room_clash.json()["detail"]
        lecturer_clash = book(physics, room_b, start, end)
        assert lecturer_clash.status_code == 409, (start, end)
        assert "lecturer" in lecturer_clash.json()["detail"]

    # These are all fine.
    ok(book(physics, room_a, "11:00", "12:00"))  # straight after
    ok(book(physics, room_a, "09:00", "11:00", weekday=1))  # another day
    art_class = ok(book(art, room_b, "09:00", "11:00"))  # other room and lecturer

    # Moving a class into a clash is blocked, and the class stays put.
    moved = client.put(
        f"{base}/schedules/{art_class['public_id']}",
        json={"room_id": room_a},
        headers=owner,
    )
    assert moved.status_code == 409
    classes = ok(client.get(f"{base}/schedules", headers=owner))
    kept = [c for c in classes if c["public_id"] == art_class["public_id"]]
    assert kept[0]["room_id"] == room_b


# --- Task assignment -------------------------------------------------------


def test_tasks_only_go_to_current_members(client):
    school = make_school(client)
    owner, users = school["owner"], school["users"]
    project = ok(
        client.post(
            f"{API}/projects/{school['id']}", json={"name": "P"}, headers=owner
        )
    )["public_id"]
    outsider = make_user(client, "outsider")

    def create(field, user_id):
        return client.post(
            f"{API}/projects/{project}/tasks",
            json={
                "title": "Task",
                "status": "todo",
                "priority": "low",
                field: user_id,
            },
            headers=owner,
        )

    unknown = "00000000-0000-0000-0000-000000000000"
    for field in ("assignee_id", "reviewer_id"):
        assert create(field, users["viewer"]["id"]).status_code == 201
        assert create(field, outsider["id"]).status_code == 400
        assert create(field, unknown).status_code == 400

    # Someone who has left is no longer a member.
    left = client.delete(
        f"{school['org']}/members/{users['viewer']['id']}", headers=owner
    )
    assert left.status_code == 204
    assert create("assignee_id", users["viewer"]["id"]).status_code == 400
