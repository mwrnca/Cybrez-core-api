"""Asking for permission, and answering."""
import pytest

from tests.helpers import API, Team, make_user, ok
from tests.test_logistics import body as delivery_body
from tests.test_units import University, make_unit, place

pytestmark = pytest.mark.usefixtures("many_accounts")
LEAVE = {"kind": "leave", "title": "Holiday", "starts_on": "2030-01-01", "ends_on": "2030-01-05"}


@pytest.fixture
def uni(client):
    return University(client)


def ask(team, who, **values):
    return ok(team.call(who, "post", "/requests", json={**LEAVE, **values}))


def step(team, who, request, action, **data):
    return team.call(who, "post", f"/requests/{request['public_id']}/{action}", json=data)


def box(team, who, name):
    return [r["title"] for r in ok(team.call(who, "get", f"/requests?box={name}"))]


def notes(team, who):
    return [n["title"] for n in ok(team.call(who, "get", f"{API}/notifications")) if n["type"] == "staff_request"]


def test_the_nearest_head_answers(uni):
    request = ask(uni, "lecturer")
    assert request["waiting_for"] == ["upublichead"]
    assert (request["unit_name"], request["can_decide"], request["can_cancel"]) == ("Public Law", False, True)
    assert box(uni, "publichead", "waiting") == ["Holiday"]
    assert box(uni, "dean", "waiting") == []
    assert step(uni, "publichead", request, "reject").status_code == 422
    done = ok(step(uni, "publichead", request, "reject", note="Exam week"))
    assert (done["status"], done["waiting_for"]) == ("rejected", [])
    assert [(e["action"], e["note"]) for e in done["events"]] == [("asked", None), ("rejected", "Exam week")]
    assert "Request rejected" in notes(uni, "lecturer")
    assert step(uni, "dean", request, "approve").status_code == 409


def test_sending_up_one_level_at_a_time(uni):
    request = ask(uni, "lecturer", kind="purchase", title="Laptop", amount="85000.50")
    assert request["amount"] == "85000.50"
    up = ok(step(uni, "publichead", request, "send-up", note="Too much for me"))
    assert up["waiting_for"] == ["udean", "udeputy"]
    assert up["can_decide"] is False
    assert step(uni, "publichead", request, "approve").status_code == 403
    # The head can still follow it.
    assert ok(uni.call("publichead", "get", f"/requests/{request['public_id']}"))["status"] == "waiting"
    up = ok(step(uni, "dean", request, "send-up"))
    assert up["waiting_for"] == ["uadmin", "uowner"]
    top = ok(uni.call("owner", "get", f"/requests/{request['public_id']}"))
    assert (top["can_decide"], top["can_send_up"]) == (True, False)
    assert step(uni, "owner", request, "send-up").status_code == 409
    assert ok(step(uni, "owner", request, "approve"))["status"] == "approved"


def test_nobody_answers_their_own_request(uni):
    request = ask(uni, "dean")
    assert request["waiting_for"] == ["uadmin", "uowner"]
    assert step(uni, "dean", request, "approve").status_code == 403
    assert uni.call("deputy", "get", f"/requests/{request['public_id']}").status_code == 404
    deputy = ask(uni, "deputy")
    assert deputy["waiting_for"] == ["udean"]
    ok(step(uni, "dean", deputy, "approve"))


def test_without_a_head_or_department_it_goes_up(uni):
    empty = make_unit(uni, "Tax Law", uni.law)
    ok(place(uni, empty, "new"))
    assert ask(uni, "new")["waiting_for"] == ["udean", "udeputy"]
    assert ask(uni, "employee")["waiting_for"] == ["uadmin", "uowner"]


def test_others_cannot_see_or_answer(client, uni):
    request = ask(uni, "lecturer")
    other = University(client, "x")
    uni.users["xdean"] = other.users["dean"]
    for who in ("bizdean", "bizstaff", "employee", "student", "xdean"):
        assert uni.call(who, "get", f"/requests/{request['public_id']}").status_code in (403, 404), who
        assert step(uni, who, request, "approve").status_code in (403, 404), who
    assert box(uni, "bizdean", "all") == []
    assert box(uni, "dean", "all") == ["Holiday"]
    assert uni.call("student", "post", "/requests", json=LEAVE).status_code == 403


def test_cancel_and_leave(uni):
    request = ask(uni, "lecturer")
    assert step(uni, "publichead", request, "cancel").status_code == 403
    assert ok(step(uni, "lecturer", request, "cancel"))["status"] == "cancelled"
    second = ask(uni, "lecturer")
    ok(uni.call("owner", "delete", f"/members/{uni.users['lecturer']['id']}"))
    seen = ok(uni.call("owner", "get", f"/requests/{second['public_id']}"))
    assert (seen["status"], seen["events"][-1]["note"]) == ("cancelled", "Left the organization")


@pytest.mark.parametrize("values", [
    {"ends_on": "2029-12-31"}, {"starts_on": None}, {"title": "  "}, {"amount": -1}, {"kind": "salary"},
])
def test_wrong_requests(uni, values):
    assert uni.call("lecturer", "post", "/requests", json={**LEAVE, **values}).status_code == 422


def test_a_lone_owner_does_not_need_to_ask(client):
    solo = Team(client, "s")
    for who in ("admin",):
        ok(solo.call("owner", "delete", f"/members/{solo.users[who]['id']}"))
    assert solo.call("owner", "post", "/requests", json=LEAVE).status_code == 400


# --- Logistics: rights that come from the department's function --------------


def test_heads_of_dispatch_and_fleet_run_their_pages(client):
    depot = Team(client, "l", "logistics")
    for who in ("dispatcher", "fleethead", "driver"):
        depot.add(who, make_user(client, f"l{who}"), "employee")
    dispatch = make_unit(depot, "Dispatch", function="dispatch")
    fleet = make_unit(depot, "Fleet", function="fleet")
    ok(place(depot, dispatch, "dispatcher", "head"))
    ok(place(depot, fleet, "fleethead", "deputy"))
    # A new name does not take the rights away.
    ok(depot.call("owner", "put", f"/units/{dispatch}", json={"name": "Control room"}))
    van = {"name": "Van", "plate": "KAA 1"}
    driver = {"user_id": depot.users["driver"]["id"]}
    assert depot.call("dispatcher", "post", "/logistics/vehicles", json=van).status_code == 403
    vehicle = ok(depot.call("fleethead", "post", "/logistics/vehicles", json=van))
    ok(depot.call("fleethead", "post", "/logistics/drivers", json=driver))
    assert depot.call("fleethead", "post", "/logistics/deliveries", json=delivery_body()).status_code == 403
    delivery = ok(depot.call("dispatcher", "post", "/logistics/deliveries", json=delivery_body()))
    url = f"/logistics/deliveries/{delivery['public_id']}"
    ok(depot.call("dispatcher", "post", f"{url}/assign", json={"driver_id": driver["user_id"], "vehicle_id": vehicle["public_id"]}))
    assert len(ok(depot.call("dispatcher", "get", "/logistics/deliveries"))) == 1
    assert ok(depot.call("fleethead", "get", "/logistics/deliveries")) == []
    assert ok(depot.call("dispatcher", "get", "/units/me"))["functions"] == ["dispatch"]
    # Losing the position ends the rights.
    ok(depot.call("owner", "patch", f"/units/{dispatch}/members/{depot.users['dispatcher']['id']}", json={"position": "member"}))
    assert depot.call("dispatcher", "post", "/logistics/deliveries", json=delivery_body()).status_code == 403
