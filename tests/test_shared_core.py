"""Calendar, announcements, messages, files, CSV import, setup and audit log."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services import upload_service
from app.services.file_storage import LocalFileStorage
from tests.helpers import API, Team, make_user, ok

pytestmark = pytest.mark.usefixtures("many_accounts")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


@pytest.fixture(autouse=True)
def uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(upload_service, "storage", LocalFileStorage(tmp_path))
    return tmp_path


def soon(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


def days(back=1, ahead=7):
    today = datetime.now(timezone.utc).date()
    return {
        "start": str(today - timedelta(days=back)),
        "end": str(today + timedelta(days=ahead)),
    }


# --- Calendar ---------------------------------------------------------------


def test_calendar_shows_own_tasks_and_organization_events(client):
    team = Team(client, "a")
    team.make_task(due_date=soon(days=2))
    ok(team.call("manager", "post", "/events", json={"title": "Party", "starts_at": soon(days=1)}))

    def titles(who):
        items = ok(team.call(who, "get", f"{API}/calendar", params=days()))
        return sorted(item["title"] for item in items)

    assert titles("employee") == ["Fix door", "Party"]
    assert titles("viewer") == ["Party"]
    # Outside the chosen days.
    far = {"start": "2020-01-01", "end": "2020-01-31"}
    assert ok(team.call("employee", "get", f"{API}/calendar", params=far)) == []
    too_long = {"start": "2020-01-01", "end": "2020-12-31"}
    assert team.call("employee", "get", f"{API}/calendar", params=too_long).status_code == 400


def test_school_calendar_has_only_my_classes_and_deadlines(client):
    school = Team(client, "s", "school")
    other_student = make_user(client, "other")
    school.add("other", other_student, "student")
    room = ok(school.call("owner", "post", "/school/rooms", json={"name": "R1"}))
    course = ok(
        school.call(
            "owner", "post", "/school/courses",
            json={"name": "Biology", "lecturer_id": school.users["employee"]["id"]},
        )
    )
    ok(
        school.call(
            "owner", "post", f"/school/courses/{course['public_id']}/students",
            json={"student_id": school.users["student"]["id"]},
        )
    )
    ok(
        school.call(
            "owner", "post", "/school/schedules",
            json={
                "course_id": course["public_id"],
                "room_id": room["public_id"],
                "weekday": datetime.now().weekday(),
                "start_time": "09:00",
                "end_time": "10:00",
            },
        )
    )
    ok(
        school.call(
            "owner", "post", f"/school/courses/{course['public_id']}/assignments",
            json={
                "title": "Essay",
                "instructions": "Write",
                "due_at": soon(days=2),
                "allowed_file_types": ["txt"],
                "max_file_size_bytes": 1000,
            },
        )
    )

    def kinds(who):
        items = ok(school.call(who, "get", f"{API}/calendar", params=days(0, 6)))
        return sorted(item["kind"] for item in items)

    assert kinds("student") == ["class", "deadline"]
    assert kinds("employee") == ["class", "deadline"]
    assert kinds("other") == []
    my_day = ok(school.call("student", "get", f"{API}/dashboard/my-day"))
    assert len(my_day["classes_today"]) == 1


def test_event_permissions_and_times(client):
    team, stranger = Team(client, "a"), Team(client, "b")
    body = {"title": "Meeting", "starts_at": soon(days=1)}
    assert team.statuses("post", "/events", json=body) == {
        "owner": 201, "admin": 201, "manager": 201, "employee": 403, "viewer": 403,
    }
    event = ok(team.call("owner", "post", "/events", json=body))["public_id"]
    backwards = {**body, "ends_at": soon(hours=1)}
    assert team.call("owner", "post", "/events", json=backwards).status_code == 422
    assert team.call("viewer", "get", f"/events/{event}").status_code == 200

    for method, extra in (("get", {}), ("put", {"json": body}), ("delete", {})):
        path = f"/events/{event}"
        assert stranger.call("owner", method, team.url + path, **extra).status_code == 403
        assert stranger.call("owner", method, path, **extra).status_code == 404
    calendar = {**days(), "organization_id": team.id}
    assert stranger.call("owner", "get", f"{API}/calendar", params=calendar).status_code == 403
    assert ok(stranger.call("owner", "get", f"{API}/calendar", params=days())) == []
    assert team.call("employee", "delete", f"/events/{event}").status_code == 403
    assert team.call("manager", "delete", f"/events/{event}").status_code == 204


# --- Announcements ----------------------------------------------------------


def test_only_admins_post_announcements_and_everyone_is_told(client):
    school, stranger = Team(client, "a", "school"), Team(client, "b")
    body = {"title": "Closed Friday", "body": "Public holiday."}
    assert school.statuses("post", "/announcements", json=body) == {
        "owner": 201, "admin": 201, "manager": 403,
        "employee": 403, "viewer": 403, "student": 403,
    }
    listed = ok(school.call("student", "get", "/announcements"))
    assert [item["author_name"] for item in listed] == ["aadmin", "aowner"]
    notes = ok(school.call("student", "get", f"{API}/notifications"))
    assert sum(note["type"] == "announcement" for note in notes) == 2

    path = f"/announcements/{listed[0]['public_id']}"
    assert stranger.call("owner", "get", school.url + "/announcements").status_code == 403
    assert stranger.call("owner", "delete", path).status_code == 404
    assert stranger.call("owner", "put", path, json=body).status_code == 404
    assert school.call("manager", "delete", path).status_code == 403
    assert school.call("admin", "delete", path).status_code == 204
    empty = {"title": "   ", "body": "x"}
    assert school.call("owner", "post", "/announcements", json=empty).status_code == 422


# --- Messages ---------------------------------------------------------------


def test_member_messages_are_private(client):
    team, stranger = Team(client, "a"), Team(client, "b")
    hello = {"recipient_id": team.users["employee"]["id"], "body": "Hello"}
    chat = ok(team.call("viewer", "post", "/messages", json=hello))
    again = ok(team.call("viewer", "post", "/messages", json=hello))
    assert again["public_id"] == chat["public_id"]

    path = f"{API}/messages/conversations/{chat['public_id']}/messages"
    ok(team.call("employee", "post", path, json={"body": "Hi"}))
    assert [m["body"] for m in ok(team.call("viewer", "get", path))] == [
        "Hello", "Hello", "Hi",
    ]
    # Not even the owner can read other people's chats.
    for outsider in (team, stranger):
        assert outsider.call("owner", "get", path).status_code == 404
        assert outsider.call("owner", "post", path, json={"body": "x"}).status_code == 404
        assert ok(outsider.call("owner", "get", f"{API}/messages/conversations")) == []

    assert stranger.call("owner", "post", team.url + "/messages", json=hello).status_code == 403
    assert stranger.call("owner", "post", "/messages", json=hello).status_code == 404
    # One notification, even after two unread messages.
    notes = ok(team.call("employee", "get", f"{API}/notifications"))
    assert sum(note["type"] == "direct_message" for note in notes) == 1


def test_leaving_closes_the_organization_chats(client):
    team = Team(client, "a")
    chat = ok(
        team.call(
            "viewer", "post", "/messages",
            json={"recipient_id": team.users["employee"]["id"], "body": "Hello"},
        )
    )
    path = f"{API}/messages/conversations/{chat['public_id']}/messages"
    ok(team.call("viewer", "delete", "/leave"))
    assert team.call("viewer", "get", path).status_code == 404
    assert ok(team.call("viewer", "get", f"{API}/messages/conversations")) == []
    assert team.call("employee", "get", path).status_code == 200
    assert team.call("employee", "post", path, json={"body": "x"}).status_code == 404


def test_students_can_only_start_chats_with_staff_they_need(client):
    school = Team(client, "a", "school")
    school.add("friend", make_user(client, "friend"), "student")
    course = ok(
        school.call(
            "owner", "post", "/school/courses",
            json={"name": "Biology", "lecturer_id": school.users["employee"]["id"]},
        )
    )

    def names(who):
        return {r["full_name"] for r in ok(school.call(who, "get", "/message-recipients"))}

    assert names("student") == {"aowner", "aadmin"}
    ok(
        school.call(
            "owner", "post", f"/school/courses/{course['public_id']}/students",
            json={"student_id": school.users["student"]["id"]},
        )
    )
    assert names("student") == {"aowner", "aadmin", "aemployee"}
    assert "friend" in names("viewer")
    to_friend = {"recipient_id": school.users["friend"]["id"], "body": "Hi"}
    assert school.call("student", "post", "/messages", json=to_friend).status_code == 404


# --- Files on tasks ---------------------------------------------------------


def upload(team, who, path, name="photo.png", data=PNG):
    return team.call(who, "post", path, files={"file": (name, data)})


def test_task_files_follow_the_task_rules(client, uploads):
    team, stranger = Team(client, "a"), Team(client, "b")
    task = team.make_task()
    path = f"{API}/tasks/{task['public_id']}/attachments"
    added = ok(upload(team, "employee", path, "../../evil name.png"))
    assert added["original_filename"] == "evil name.png"
    assert [file.parent for file in uploads.iterdir()] == [uploads]
    file_path = f"{path}/{added['public_id']}"

    expected = {"owner": 200, "admin": 200, "manager": 200, "employee": 200, "viewer": 404}
    assert team.statuses("get", path) == expected
    assert team.statuses("get", f"{file_path}/file") == expected
    response = team.call("employee", "get", f"{file_path}/file")
    assert response.content == PNG
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.headers["x-content-type-options"] == "nosniff"

    for method, target in (
        ("get", path), ("get", f"{file_path}/file"), ("delete", file_path),
    ):
        assert stranger.call("owner", method, target).status_code == 403
    assert upload(stranger, "owner", path).status_code == 403
    # A file cannot be reached through another task.
    other = stranger.make_task()
    other_path = f"{API}/tasks/{other['public_id']}/attachments/{added['public_id']}"
    assert stranger.call("owner", "get", f"{other_path}/file").status_code == 404

    assert team.call("employee", "delete", file_path).status_code == 204
    assert list(uploads.iterdir()) == []


def test_task_files_check_type_size_and_role(client, monkeypatch):
    from app.api.v1.endpoints import task_attachments

    team = Team(client, "a")
    path = f"{API}/tasks/{team.make_task()['public_id']}/attachments"
    assert upload(team, "owner", path, "run.exe", b"MZ").status_code == 415
    assert upload(team, "owner", path, "page.html", b"<b>").status_code == 415
    assert upload(team, "owner", path, "fake.png", b"<script>").status_code == 415
    assert upload(team, "owner", path, "empty.txt", b"").status_code == 400
    assert upload(team, "owner", path, "list.csv", b"a,b").status_code == 201
    monkeypatch.setattr(task_attachments, "MAX_BYTES", 5)
    assert upload(team, "owner", path).status_code == 413
    monkeypatch.setattr(task_attachments, "MAX_BYTES", 500)
    monkeypatch.setattr(task_attachments, "MAX_FILES_PER_TASK", 1)
    assert upload(team, "owner", path).status_code == 409

    # A viewer who has a task can read its files, but not add any.
    monkeypatch.undo()
    path = f"{API}/tasks/{team.make_task('viewer')['public_id']}/attachments"
    assert team.call("viewer", "get", path).status_code == 200
    assert upload(team, "viewer", path).status_code == 403


def test_manager_can_delete_any_file_but_an_employee_only_their_own(client):
    team = Team(client, "a")
    path = f"{API}/tasks/{team.make_task()['public_id']}/attachments"
    by_owner = ok(upload(team, "owner", path))["public_id"]
    by_employee = ok(upload(team, "employee", path))["public_id"]
    can_delete = {
        item["public_id"]: item["can_delete"]
        for item in ok(team.call("employee", "get", path))
    }
    assert can_delete == {by_owner: False, by_employee: True}
    assert team.call("employee", "delete", f"{path}/{by_owner}").status_code == 403
    assert team.call("manager", "delete", f"{path}/{by_employee}").status_code == 204


# --- Dashboard and setup ----------------------------------------------------


def test_dashboard_numbers_follow_the_role(client):
    team, stranger = Team(client, "a"), Team(client, "b")
    team.make_task(due_date=soon(days=-3))
    ok(team.call("owner", "post", "/events", json={"title": "Party", "starts_at": soon(days=1)}))

    def numbers(who):
        data = ok(team.call(who, "get", "/dashboard"))
        return data["open_tasks"], data["overdue_tasks"], data["upcoming_events"]

    assert numbers("manager") == (1, 1, 1)
    assert numbers("employee") == (1, 1, 1)
    assert numbers("viewer") == (0, 0, 1)
    assert stranger.call("owner", "get", team.url + "/dashboard").status_code == 403


def test_setup_checklist(client):
    owner = make_user(client, "new")
    organization = ok(
        client.post(
            f"{API}/organizations",
            json={"name": "New school", "organization_type": "school"},
            headers=owner["headers"],
        )
    )
    url = f"{API}/organizations/{organization['public_id']}/setup-checklist"

    def done():
        data = ok(client.get(url, headers=owner["headers"]))
        return {step["key"] for step in data["steps"] if step["done"]}

    assert done() == set()
    ok(
        client.post(
            f"{API}/organizations/{organization['public_id']}/school/rooms",
            json={"name": "R1"},
            headers=owner["headers"],
        )
    )
    assert done() == {"room"}
    assert ok(client.post(f"{url}/dismiss", headers=owner["headers"]))["dismissed"]
    assert ok(client.post(f"{url}/dismiss", headers=owner["headers"]))["dismissed"]

    team = Team(client, "a")
    assert team.statuses("get", "/setup-checklist") == {
        "owner": 200, "admin": 200, "manager": 403, "employee": 403, "viewer": 403,
    }
    assert team.call("owner", "get", url).status_code == 403


# --- CSV import -------------------------------------------------------------


def test_csv_import_previews_then_invites(client):
    team = Team(client, "a")
    new = make_user(client, "new")
    csv = (
        "\ufeffName,Email,Role\n"
        "New,NEW@example.com,manager\n"
        "Again,new@example.com,viewer\n"
        "Nobody,nobody@example.com,viewer\n"
        "Bad,not-an-email,viewer\n"
        "Boss,new@example.com,owner\n"
        f"Old,{team.users['viewer']['email']},viewer\n"
        "\n"
    ).encode()
    files = {"file": ("members.csv", csv)}

    preview = ok(team.call("owner", "post", "/member-import/preview", files=files))
    assert (preview["ready"], preview["errors"]) == (1, 5)
    assert [row["row"] for row in preview["rows"]] == [2, 3, 4, 5, 6, 7]
    assert ok(team.call("owner", "get", f"{API}/invitations/{team.id}")) == []

    result = ok(team.call("owner", "post", "/member-import", files=files))
    assert result["invited"] == 1
    invitations = ok(team.call("owner", "get", f"{API}/invitations/{team.id}"))
    assert [(i["email"].lower(), i["role"]) for i in invitations] == [
        ("new@example.com", "manager")
    ]
    notes = ok(client.get(f"{API}/notifications", headers=new["headers"]))
    assert [note["type"] for note in notes] == ["invitation"]
    # Importing the same file twice does not invite twice.
    assert ok(team.call("owner", "post", "/member-import", files=files))["invited"] == 0


def test_csv_import_rules(client):
    team, stranger = Team(client, "a"), Team(client, "b")
    files = {"file": ("m.csv", b"email;role\nx@example.com;viewer\n")}
    for path in ("/member-import/preview", "/member-import"):
        assert team.statuses("post", path, files=files) == {
            "owner": 200, "admin": 403, "manager": 403, "employee": 403, "viewer": 403,
        }
        assert stranger.call("owner", "post", team.url + path, files=files).status_code == 403
    for bad in (b"", b"name\nBob\n", b"email\n", b"\xff\xfe\x00", b"email\n" + b"a@b.co\n" * 201):
        response = team.call(
            "owner", "post", "/member-import/preview", files={"file": ("m.csv", bad)}
        )
        assert response.status_code == 400, bad[:20]


# --- Audit log --------------------------------------------------------------


def test_audit_log_is_for_admins_and_names_who_did_it(client):
    team, stranger = Team(client, "a"), Team(client, "b")
    assert team.statuses("get", "/audit-log") == {
        "owner": 200, "admin": 200, "manager": 403, "employee": 403, "viewer": 403,
    }
    assert stranger.call("owner", "get", team.url + "/audit-log").status_code == 403

    ok(
        team.call(
            "admin", "patch", f"/members/{team.users['viewer']['id']}",
            json={"role": "employee"},
        )
    )
    page = ok(
        team.call("owner", "get", "/audit-log", params={"action": "member_role_updated"})
    )
    assert page["total"] == 1
    assert page["items"][0]["user_name"] == "aadmin"
    assert page["items"][0]["description"] == "Changed aviewer's role to employee"

    first = ok(team.call("owner", "get", "/audit-log", params={"limit": 2}))
    rest = ok(team.call("owner", "get", "/audit-log", params={"limit": 100, "offset": 2}))
    assert len(first["items"]) == 2
    assert len(rest["items"]) == first["total"] - 2
    by_admin = {"user_id": team.users["admin"]["id"]}
    assert ok(team.call("owner", "get", "/audit-log", params=by_admin))["total"] == 1


# --- Search -----------------------------------------------------------------


def test_search_treats_symbols_as_text_and_hides_deleted_projects(client):
    team = Team(client, "a")
    task = team.make_task()

    def search(query):
        return ok(team.call("owner", "get", f"{API}/search/", params={"q": query}))

    assert search("%") == []
    member = next(r for r in search("aviewer") if r["type"] == "Member")
    assert member["url"] == f"/organizations/{team.id}/members"
    assert [r["type"] for r in search("Fix door")] == ["Task"]
    ok(team.call("owner", "delete", f"{API}/projects/{task['project_public_id']}"))
    assert search("Fix door") == []


def test_lecturer_cannot_leave_while_teaching(client):
    school = Team(client, "a", "school")
    ok(
        school.call(
            "owner", "post", "/school/courses",
            json={"name": "Biology", "lecturer_id": school.users["employee"]["id"]},
        )
    )
    assert school.call("employee", "delete", "/leave").status_code == 400
    assert school.call("viewer", "delete", "/leave").status_code == 204
