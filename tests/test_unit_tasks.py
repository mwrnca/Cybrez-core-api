"""Work in a department: who gives it, who does it, who approves it."""
import pytest

from tests.helpers import API, make_user, ok
from tests.test_units import University, make_unit, place

pytestmark = pytest.mark.usefixtures("many_accounts")


@pytest.fixture
def uni(client):
    team = University(client)
    team.project = ok(
        team.call("owner", "post", f"{API}/projects/{team.id}", json={"name": "Work"})
    )["public_id"]
    return team


def body(team, unit=None, who=None, **values):
    return {
        "title": "Mark essays",
        "status": "todo",
        "priority": "medium",
        "organization_unit_id": unit,
        "assignee_id": team.users[who]["id"] if who else None,
        **values,
    }


def give(team, by, unit=None, who=None, **values):
    return team.call(
        by, "post", f"{API}/projects/{team.project}/tasks",
        json=body(team, unit, who, **values),
    )


def act(team, who, task, action, **data):
    return team.call(
        who, "post", f"{API}/tasks/{task['public_id']}/{action}", json=data
    )


def submitted(team, by, unit, who, **values):
    task = ok(give(team, by, unit, who, **values))
    return ok(act(team, who, task, "submit", result="Finished"))


def can_open(team, task):
    codes = team.statuses("get", f"{API}/tasks/{task['public_id']}")
    return {who for who, code in codes.items() if code == 200}


def types(team, who):
    notes = ok(team.call(who, "get", f"{API}/notifications"))
    return [note["type"] for note in notes]


def history(team, who, task):
    page = ok(team.call(who, "get", f"{API}/tasks/{task['public_id']}/workspace"))
    return [line["action"] for line in page["activity"]]


def test_the_whole_flow_in_a_department(uni):
    task = ok(give(uni, "dean", uni.public_law, "lecturer"))
    assert task["needs_approval"] is True
    assert act(uni, "dean", task, "start").status_code == 400
    assert ok(act(uni, "lecturer", task, "start"))["status"] == "in_progress"
    assert ok(act(uni, "lecturer", task, "submit", result="v1"))["status"] == "review"
    # The nearest head is asked, and the Dean above may approve too.
    assert "task_review" in types(uni, "publichead")
    assert "task_review" not in types(uni, "dean")
    back = ok(act(uni, "publichead", task, "return", feedback="Add page 2"))
    assert (back["status"], back["reviewer_feedback"]) == ("in_progress", "Add page 2")
    ok(act(uni, "lecturer", task, "submit", result="v2"))
    assert ok(act(uni, "dean", task, "approve"))["status"] == "done"
    assert types(uni, "lecturer").count("task_reviewed") == 2
    assert set(history(uni, "dean", task)) >= {
        "task_created", "task_assigned", "task_started", "task_submitted",
        "task_returned", "task_approved",
    }


def test_a_dean_works_only_in_their_own_part(uni):
    assert give(uni, "dean", uni.business, "bizstaff").status_code == 403
    assert give(uni, "dean", uni.law, "bizstaff").status_code == 403
    assert give(uni, "dean", None, "lecturer").status_code == 403
    assert give(uni, "lecturer", uni.public_law, "lecturer").status_code == 403
    task = submitted(uni, "bizdean", uni.business, "bizstaff")
    for who in ("dean", "publichead", "bizstaff", "employee"):
        assert act(uni, who, task, "approve").status_code >= 400, who
    url = f"{API}/tasks/{task['public_id']}"
    changed = body(uni, uni.business, "bizstaff", title="Mine now")
    assert uni.call("dean", "put", url, json=changed).status_code in (403, 404)
    ok(act(uni, "bizdean", task, "approve"))


def test_a_head_of_another_organization_can_do_nothing(client, uni):
    other = University(client, "x")
    task = submitted(uni, "dean", uni.public_law, "lecturer")
    uni.users["xdean"] = other.users["dean"]
    assert "xdean" not in can_open(uni, task)
    assert act(uni, "xdean", task, "approve").status_code >= 400
    assert give(uni, "xdean", uni.law).status_code >= 400
    assert uni.call("xdean", "get", "/units/work").status_code >= 400


def test_editing_cannot_finish_a_task_that_needs_approval(uni):
    task = ok(give(uni, "dean", uni.public_law, "lecturer"))
    url = f"{API}/tasks/{task['public_id']}"
    for who in ("dean", "owner"):
        for status in ("done", "review"):
            data = body(uni, uni.public_law, "lecturer", status=status)
            assert uni.call(who, "put", url, json=data).status_code == 400
        # Also not by turning approval off in the same step.
        data = body(
            uni, uni.public_law, "lecturer", status="done", needs_approval=False
        )
        assert uni.call(who, "put", url, json=data).status_code == 400


def test_small_tasks_need_no_approval(uni):
    task = ok(give(uni, "dean", uni.public_law, "lecturer", needs_approval=False))
    assert ok(act(uni, "lecturer", task, "submit", result="ok"))["status"] == "done"


def test_nobody_approves_their_own_work(uni, db):
    task = submitted(uni, "dean", uni.law, "dean")
    assert task["status"] == "review"
    assert act(uni, "dean", task, "approve").status_code == 400
    # The deputy is below the head, so it goes up to the admins.
    assert act(uni, "deputy", task, "approve").status_code == 400
    url = f"{API}/tasks/{task['public_id']}"
    data = body(uni, uni.law, "dean", status="review", needs_approval=False)
    assert uni.call("dean", "put", url, json=data).status_code == 403
    ok(act(uni, "admin", task, "approve"))


def test_without_a_head_the_approval_goes_up(uni):
    empty = make_unit(uni, "Tax Law", uni.law)
    ok(place(uni, empty, "new"))
    task = submitted(uni, "dean", empty, "new")
    assert "task_review" in types(uni, "dean")
    ok(act(uni, "dean", task, "approve"))


def test_the_owner_alone_is_not_blocked(client):
    owner = make_user(client, "solo")
    org = ok(client.post(f"{API}/organizations", json={"name": "Solo"}, headers=owner["headers"]))["public_id"]
    unit = ok(client.post(f"{API}/organizations/{org}/units", json={"name": "All"}, headers=owner["headers"]))["public_id"]
    project = ok(client.post(f"{API}/projects/{org}", json={"name": "P"}, headers=owner["headers"]))["public_id"]
    task = ok(client.post(
        f"{API}/projects/{project}/tasks", headers=owner["headers"],
        json={"title": "T", "status": "todo", "priority": "low", "assignee_id": owner["id"], "organization_unit_id": unit},
    ))
    url = f"{API}/tasks/{task['public_id']}/submit"
    assert ok(client.post(url, json={"result": "x"}, headers=owner["headers"]))["status"] == "done"


def test_a_chosen_approver_must_be_above_the_person(uni):
    ids = {who: uni.users[who]["id"] for who in uni.users}
    bad = give(uni, "dean", uni.public_law, "lecturer", reviewer_id=ids["bizdean"])
    assert bad.status_code == 400
    task = submitted(uni, "dean", uni.public_law, "lecturer", reviewer_id=ids["dean"])
    assert act(uni, "publichead", task, "approve").status_code == 400
    ok(act(uni, "dean", task, "approve"))


def test_work_for_another_department_waits_for_its_head(uni):
    # The Dean cannot choose the person there.
    task = ok(give(uni, "dean", uni.business, title="Send the budget"))
    assert "task_to_allocate" in types(uni, "bizdean")
    work = ok(uni.call("bizdean", "get", "/units/work"))
    assert [item["title"] for item in work["to_allocate"]] == ["Send the budget"]
    # The sender can follow it, but not hand it out.
    assert {"dean", "bizdean", "owner", "admin", "manager"} == can_open(uni, task)
    url = f"{API}/tasks/{task['public_id']}"
    given = body(uni, uni.business, "bizstaff", title="Send the budget")
    assert uni.call("dean", "put", url, json=given).status_code == 403
    ok(uni.call("bizdean", "put", url, json=given))
    assert "task_assignment" in types(uni, "bizstaff")
    assert ok(uni.call("bizdean", "get", "/units/work"))["to_allocate"] == []


def test_moving_a_department_changes_rights_straight_away(uni):
    task = submitted(uni, "dean", uni.public_law, "lecturer")
    ok(uni.call(
        "owner", "put", f"/units/{uni.public_law}",
        json={"name": "Public Law", "parent_unit_id": uni.business},
    ))
    assert "dean" in can_open(uni, task)  # The Dean created it.
    assert act(uni, "dean", task, "approve").status_code == 400
    assert "bizdean" in can_open(uni, task)
    ok(act(uni, "bizdean", task, "approve"))


def test_the_same_people_see_a_task_everywhere(uni):
    due = "2030-01-15T10:00:00Z"
    task = ok(give(uni, "publichead", uni.public_law, "lecturer", title="Secret exam", due_date=due))
    task_url = f"{API}/tasks/{task['public_id']}"
    ok(uni.call("lecturer", "post", f"{API}/comments/task/{task['public_id']}", json={"content": "Secret note"}))
    expected = {"owner", "admin", "manager", "dean", "deputy", "publichead", "lecturer"}
    assert can_open(uni, task) == expected

    def sees(who, path, text="Secret"):
        response = uni.call(who, "get", path)
        return response.status_code == 200 and text in response.text

    for path in (
        f"{API}/projects/{uni.project}/tasks",
        f"{task_url}/workspace",
        f"{API}/comments/task/{task['public_id']}",
        f"{API}/search?q=Secret",
        f"{API}/activity-logs/{uni.id}",
    ):
        assert {who for who in uni.users if sees(who, path)} == expected, path
    files = {
        who for who, code in uni.statuses("get", f"{task_url}/attachments").items()
        if code == 200
    }
    assert files == expected
    counted = {
        who for who in uni.users
        if ok(uni.call(who, "get", "/dashboard"))["open_tasks"]
    }
    assert counted == expected
    calendar = f"{API}/calendar?start=2030-01-01&end=2030-01-31"
    assert {who for who in uni.users if sees(who, calendar)} == {"lecturer"}


def test_old_tasks_without_a_department_keep_the_old_rules(uni):
    task = uni.make_task("employee")
    assert can_open(uni, task) == {"owner", "admin", "manager", "employee"}
    comments = f"{API}/comments/task/{task['public_id']}"
    assert uni.call("lecturer", "get", comments).status_code == 200
    data = body(uni, None, "employee", status="done")
    done = ok(uni.call("manager", "put", f"{API}/tasks/{task['public_id']}", json=data))
    assert done["status"] == "done"


def test_my_department_page(uni):
    late = "2020-01-01T00:00:00Z"
    ok(give(uni, "dean", uni.public_law, "lecturer", title="Late", due_date=late))
    submitted(uni, "dean", uni.public_law, "lecturer", title="Check me")
    ok(give(uni, "dean", uni.law, title="Nobody yet"))
    submitted(uni, "bizdean", uni.business, "bizstaff", title="Not ours")
    work = ok(uni.call("dean", "get", "/units/work"))
    assert [i["title"] for i in work["to_approve"]] == ["Check me"]
    assert [i["title"] for i in work["to_allocate"]] == ["Nobody yet"]
    assert [i["title"] for i in work["late"]] == ["Late"]
    assert (work["people"][0]["full_name"], work["people"][0]["open_tasks"], work["people"][0]["late_tasks"]) == ("ulecturer", 2, 1)
    assert "ubizstaff" not in [p["full_name"] for p in work["people"]]
    small = ok(uni.call("dean", "get", f"/units/work?unit_id={uni.public_law}"))
    assert small["to_allocate"] == []
    assert uni.call("dean", "get", f"/units/work?unit_id={uni.business}").status_code == 403
    assert uni.call("lecturer", "get", "/units/work").status_code == 403


def test_open_work_goes_back_when_someone_leaves(uni):
    task = ok(give(uni, "dean", uni.public_law, "lecturer", title="Half done"))
    path = f"/members/{uni.users['lecturer']['id']}"
    assert [w["title"] for w in ok(uni.call("owner", "get", f"{path}/open-work"))] == ["Half done"]
    assert ok(uni.call("bizdean", "get", f"{path}/open-work")) == []
    ok(uni.call("owner", "delete", path))
    now = ok(uni.call("dean", "get", f"{API}/tasks/{task['public_id']}"))
    assert (now["assignee_id"], now["status"]) == (None, "todo")
    assert "task_to_allocate" in types(uni, "publichead")


def test_a_head_makes_projects_for_their_department(uni):
    url = f"{API}/projects/{uni.id}"
    assert uni.call("dean", "post", url, json={"name": "P"}).status_code == 403
    assert uni.call("dean", "post", url, json={"name": "P", "unit_id": uni.business}).status_code == 403
    project = ok(uni.call("dean", "post", url, json={"name": "P", "unit_id": uni.law}))
    assert project["unit_name"] == "Law"
    edit = f"{API}/projects/{project['public_id']}"
    ok(uni.call("dean", "put", edit, json={"name": "P2"}))
    assert uni.call("bizdean", "put", edit, json={"name": "P3"}).status_code == 403
