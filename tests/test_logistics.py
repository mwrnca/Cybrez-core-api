"""Logistics module: vehicles, drivers, deliveries and proof of delivery."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services import upload_service
from app.services.file_storage import LocalFileStorage
from tests.helpers import API, Team, make_user, ok

pytestmark = pytest.mark.usefixtures("many_accounts")
PHOTO = b"\xff\xd8\xff" + b"0" * 20


@pytest.fixture(autouse=True)
def uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(upload_service, "storage", LocalFileStorage(tmp_path))
    return tmp_path


def at(hours):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def body(start=1, end=2, **values):
    return {
        "title": "Parcel",
        "pickup_address": "Depot",
        "dropoff_address": "Market street 1",
        "recipient_name": "Brian",
        "recipient_phone": "0711",
        "scheduled_start": at(start),
        "scheduled_end": at(end),
        **values,
    }


class Depot(Team):
    """A logistics company with two drivers and two vehicles."""

    def __init__(self, client, prefix="d"):
        super().__init__(client, prefix, "logistics")
        self.add("driver2", make_user(client, f"{prefix}driver2"), "employee")
        for who in ("employee", "driver2"):
            ok(
                self.call(
                    "manager", "post", "/logistics/drivers",
                    json={"user_id": self.users[who]["id"]},
                )
            )
        self.vehicles = [
            ok(
                self.call(
                    "manager", "post", "/logistics/vehicles",
                    json={"name": "Van", "plate": plate},
                )
            )["public_id"]
            for plate in ("kaa 001a", "KAA 002B")
        ]

    def new(self, start=1, end=2, **values):
        data = body(start, end, **values)
        return ok(self.call("manager", "post", "/logistics/deliveries", json=data))["public_id"]

    def assign(self, delivery, driver="employee", vehicle=0, who="manager"):
        return self.call(
            who, "post", f"/logistics/deliveries/{delivery}/assign",
            json={
                "driver_id": self.users[driver]["id"],
                "vehicle_id": self.vehicles[vehicle],
            },
        )

    def move(self, delivery, status, who="employee", **values):
        return self.call(
            who, "patch", f"/logistics/deliveries/{delivery}/status",
            json={"status": status, **values},
        )

    def prove(self, delivery, who="employee", name="Brian", photo=PHOTO, filename="p.jpg"):
        return self.call(
            who, "post", f"/logistics/deliveries/{delivery}/proof",
            data={"received_by": name}, files={"photo": (filename, photo)},
        )


def test_one_driver_and_one_vehicle_at_a_time(client):
    depot = Depot(client)
    first, second = depot.new(1, 3), depot.new(2, 4)
    ok(depot.assign(first))
    assert depot.assign(second, "employee", 1).status_code == 409  # same driver
    assert depot.assign(second, "driver2", 0).status_code == 409  # same vehicle
    ok(depot.assign(second, "driver2", 1))

    after = depot.new(5, 6)
    ok(depot.assign(after))
    path = f"/logistics/deliveries/{after}"
    assert depot.call("manager", "put", path, json=body(2, 6)).status_code == 409
    ok(depot.call("manager", "put", path, json=body(7, 8)))
    # Giving it back frees the driver and the vehicle.
    ok(depot.move(first, "pending", "manager"))
    third = depot.new(1, 3)
    ok(depot.assign(third))


def test_a_late_delivery_keeps_the_driver_busy(client):
    depot = Depot(client)
    late = depot.new(-5, -3)
    ok(depot.assign(late))
    ok(depot.move(late, "picked_up"))
    now = depot.new(-1, 2)
    assert depot.assign(now).status_code == 409
    ok(depot.assign(now, "driver2", 1))
    # Planned for later, but it cannot start before the late one is done.
    later = depot.new(3, 4)
    ok(depot.assign(later))
    assert depot.move(later, "picked_up").status_code == 409


def test_status_flow_and_proof(client, uploads):
    depot = Depot(client)
    delivery = depot.new()
    assert depot.move(delivery, "picked_up", "manager").status_code == 409
    ok(depot.assign(delivery))
    assert depot.move(delivery, "in_transit").status_code == 409
    assert depot.prove(delivery).status_code == 409
    ok(depot.move(delivery, "picked_up"))
    path = f"/logistics/deliveries/{delivery}"
    assert depot.call("manager", "put", path, json=body()).status_code == 409
    assert depot.call("manager", "delete", path).status_code == 409
    assert depot.move(delivery, "pending", "manager").status_code == 409
    ok(depot.move(delivery, "in_transit"))
    assert depot.move(delivery, "delivered").status_code == 422  # needs proof
    assert depot.prove(delivery, name="  ").status_code == 400
    assert depot.prove(delivery, photo=b"%PDF-", filename="p.pdf").status_code == 415
    assert depot.prove(delivery, photo=b"<script>").status_code == 415
    assert list(uploads.iterdir()) == []

    done = ok(depot.prove(delivery))
    assert (done["status"], done["received_by"]) == ("delivered", "Brian")
    assert depot.prove(delivery).status_code == 409
    assert len(list(uploads.iterdir())) == 1
    for who, code in (("employee", 200), ("manager", 200), ("driver2", 404), ("viewer", 404)):
        assert depot.call(who, "get", f"{path}/proof").status_code == code, who
    assert depot.call("manager", "get", f"{path}/proof").content == PHOTO


def test_failed_delivery_needs_a_reason_and_can_be_tried_again(client):
    depot = Depot(client)
    delivery = depot.new()
    ok(depot.assign(delivery))
    assert depot.move(delivery, "failed").status_code == 422
    assert ok(depot.move(delivery, "failed", reason="Closed"))["failure_reason"] == "Closed"
    assert depot.move(delivery, "pending", "employee").status_code == 403
    again = ok(depot.move(delivery, "pending", "manager"))
    assert (again["driver_id"], again["failure_reason"]) == (None, None)
    ok(depot.call("manager", "delete", f"/logistics/deliveries/{delivery}"))


def test_drivers_see_only_their_own_deliveries(client):
    depot = Depot(client)
    mine, other = depot.new(1, 2, title="Mine"), depot.new(1, 2, title="Other")
    ok(depot.assign(mine))
    ok(depot.assign(other, "driver2", 1))

    def titles(who, path="/logistics/deliveries", **params):
        return sorted(d["title"] for d in ok(depot.call(who, "get", path, params=params)))

    assert titles("manager") == ["Mine", "Other"]
    assert titles("employee") == ["Mine"]
    assert titles("viewer") == []
    today = {"day_start": at(-1), "day_end": at(10)}
    assert titles("employee", "/logistics/my-deliveries", **today) == ["Mine"]
    assert titles("manager", "/logistics/my-deliveries", **today) == []
    tomorrow = {"day_start": at(24), "day_end": at(48)}
    # Not finished, so it stays in the list the next day.
    assert titles("employee", "/logistics/my-deliveries", **tomorrow) == ["Mine"]

    for method, path, extra in (
        ("patch", "/status", {"json": {"status": "picked_up"}}),
        ("get", "/notes", {}),
        ("post", "/notes", {"json": {"body": "x"}}),
        ("get", "/proof", {}),
    ):
        url = f"/logistics/deliveries/{other}{path}"
        assert depot.call("employee", method, url, **extra).status_code == 404, path
    ok(
        depot.call(
            "employee", "post", f"/logistics/deliveries/{mine}/notes",
            json={"body": "Ring twice"},
        )
    )
    notes = ok(depot.call("manager", "get", f"/logistics/deliveries/{mine}/notes"))
    assert [(n["author_name"], n["body"]) for n in notes] == [("demployee", "Ring twice")]

    day = datetime.now(timezone.utc).date()
    calendar = ok(
        depot.call(
            "employee", "get", f"{API}/calendar",
            params={"start": str(day), "end": str(day + timedelta(days=1))},
        )
    )
    assert [(i["kind"], i["title"]) for i in calendar] == [("delivery", "Mine")]
    told = ok(depot.call("employee", "get", f"{API}/notifications"))
    assert [n["type"] for n in told] == ["delivery"]


def test_only_managers_plan(client):
    depot = Depot(client)
    delivery = depot.new()
    vehicle = f"/logistics/vehicles/{depot.vehicles[0]}"
    driver = f"/logistics/drivers/{depot.users['driver2']['id']}"
    plan = [
        ("post", "/logistics/vehicles", {"json": {"name": "x", "plate": "x"}}),
        ("put", vehicle, {"json": {"name": "x", "plate": "x"}}),
        ("delete", vehicle, {}),
        ("post", "/logistics/drivers", {"json": {"user_id": depot.users["viewer"]["id"]}}),
        ("delete", driver, {}),
        ("post", "/logistics/deliveries", {"json": body()}),
        ("put", f"/logistics/deliveries/{delivery}", {"json": body()}),
        ("delete", f"/logistics/deliveries/{delivery}", {}),
    ]
    for method, path, extra in plan:
        assert depot.statuses(method, path, ["employee", "viewer"], **extra) == {
            "employee": 403, "viewer": 403,
        }, path
    assert depot.assign(delivery, who="employee").status_code == 403
    # Viewers cannot be drivers, and nobody can be one twice.
    for who, code in (("viewer", 400), ("employee", 409)):
        response = depot.call(
            "manager", "post", "/logistics/drivers",
            json={"user_id": depot.users[who]["id"]},
        )
        assert response.status_code == code


def test_vehicles_and_drivers_in_use(client):
    depot = Depot(client)
    vehicle = f"/logistics/vehicles/{depot.vehicles[0]}"
    listed = ok(depot.call("viewer", "get", "/logistics/vehicles"))
    assert [v["plate"] for v in listed] == ["KAA 001A", "KAA 002B"]
    twice = {"name": "Van", "plate": "KAA  002b"}
    assert depot.call("manager", "put", vehicle, json=twice).status_code == 409

    resting = {"name": "Van", "plate": "KAA 001A", "is_active": False}
    ok(depot.call("manager", "put", vehicle, json=resting))
    delivery = depot.new()
    assert depot.assign(delivery).status_code == 409
    ok(depot.call("manager", "put", vehicle, json={**resting, "is_active": True}))
    ok(depot.assign(delivery))

    assert depot.call("manager", "delete", vehicle).status_code == 409
    driver = f"/logistics/drivers/{depot.users['employee']['id']}"
    assert depot.call("manager", "delete", driver).status_code == 409
    # The driver cannot leave, or be removed, with work to do.
    assert depot.call("employee", "delete", "/leave").status_code == 400
    member = f"/members/{depot.users['employee']['id']}"
    assert depot.call("owner", "delete", member).status_code == 400
    ok(depot.move(delivery, "pending", "manager"))
    ok(depot.call("employee", "delete", "/leave"))
    drivers = ok(depot.call("manager", "get", "/logistics/drivers"))
    assert [d["full_name"] for d in drivers] == ["ddriver2"]


def test_other_organizations_see_and_change_nothing(client):
    depot, rival, shop = Depot(client), Depot(client, "r"), Team(client, "s")
    delivery = depot.new()
    ok(depot.assign(delivery))
    path = f"/logistics/deliveries/{delivery}"
    vehicle = f"/logistics/vehicles/{depot.vehicles[0]}"
    ids = {"driver_id": depot.users["employee"]["id"], "vehicle_id": depot.vehicles[0]}
    photo = {"data": {"received_by": "x"}, "files": {"photo": ("p.jpg", PHOTO)}}
    calls = [
        ("get", "/logistics/vehicles", {}),
        ("get", "/logistics/drivers", {}),
        ("get", "/logistics/deliveries", {}),
        ("put", vehicle, {"json": {"name": "x", "plate": "x"}}),
        ("delete", vehicle, {}),
        ("delete", f"/logistics/drivers/{ids['driver_id']}", {}),
        ("put", path, {"json": body()}),
        ("delete", path, {}),
        ("post", f"{path}/assign", {"json": ids}),
        ("patch", f"{path}/status", {"json": {"status": "picked_up"}}),
        ("post", f"{path}/proof", photo),
        ("get", f"{path}/proof", {}),
        ("get", f"{path}/notes", {}),
        ("post", f"{path}/notes", {"json": {"body": "x"}}),
    ]
    for method, url, extra in calls:
        assert rival.call("owner", method, depot.url + url, **extra).status_code == 403, url
        assert shop.call("owner", method, url, **extra).status_code == 404, url
        own = rival.call("owner", method, url, **extra)
        if method == "get" and own.status_code == 200:
            text = own.text
            assert delivery not in text and depot.vehicles[0] not in text
            assert ids["driver_id"] not in text
        else:
            assert own.status_code == 404, url

    # Their own delivery cannot use the other company's driver or vehicle.
    own = rival.new()
    for mixed in (
        {**ids, "vehicle_id": rival.vehicles[0]},
        {**ids, "driver_id": rival.users["employee"]["id"]},
    ):
        url = f"/logistics/deliveries/{own}/assign"
        assert rival.call("owner", "post", url, json=mixed).status_code == 404


def test_logistics_dashboard(client):
    depot = Depot(client)
    first = depot.new(1, 2)
    depot.new(3, 4)
    ok(depot.assign(first))
    ok(depot.move(first, "picked_up"))

    def numbers(who):
        return [n["value"] for n in ok(depot.call(who, "get", "/dashboard"))["type_numbers"]]

    assert numbers("manager") == [1, 1]
    assert numbers("employee") == [1, 0]
    assert numbers("viewer") == [0, 0]
