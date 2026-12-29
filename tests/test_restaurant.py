"""Restaurant: menu, tables, guest orders without an account, and the kitchen."""
import uuid
from datetime import date

import pytest

from app.config.settings import settings
from tests.helpers import API, Team, make_user, ok

pytestmark = pytest.mark.usefixtures("many_accounts")
GUEST = f"{API}/guest"


class Restaurant(Team):
    def __init__(self, client, prefix="r"):
        super().__init__(client, prefix, "restaurant")

    def dish(self, name="Chapati", price=50, section="Food", who="manager"):
        return ok(
            self.call(
                who, "post", "/restaurant/menu",
                json={"section": section, "name": name, "price": price},
            )
        )

    def table(self, name="Table 1"):
        return ok(
            self.call("manager", "post", "/restaurant/tables", json={"names": [name]})
        )[0]

    def orders(self, view="open", who="employee"):
        return ok(
            self.call(who, "get", "/restaurant/orders", params={"view": view})
        )

    def move(self, order_id, status, who="employee"):
        return self.call(
            who, "patch", f"/restaurant/orders/{order_id}", json={"status": status}
        )


def order_body(*lines, total, **values):
    return {
        "request_key": str(uuid.uuid4()),
        "lines": [
            {"item_id": dish["public_id"], "quantity": count} for dish, count in lines
        ],
        "expected_total": total,
        **values,
    }


def send(client, table, *lines, total, **values):
    """No Authorization header: a guest has no account."""
    return client.post(
        f"{GUEST}/tables/{table['token']}/orders",
        json=order_body(*lines, total=total, **values),
    )


def test_a_guest_orders_and_the_kitchen_cooks(client):
    place = Restaurant(client)
    tea, chapati = place.dish("Tea", 30.5, "Drinks"), place.dish()
    table = place.table("Table 4")

    page = ok(client.get(f"{GUEST}/tables/{table['token']}"))
    assert (page["restaurant_name"], page["table_name"]) == ("rorg", "Table 4")
    assert [section["name"] for section in page["sections"]] == ["Drinks", "Food"]
    assert page["currency"] == "KES"

    order = ok(
        send(client, table, (tea, 2), (chapati, 3), total=211, note="No sugar")
    )
    assert (order["number"], order["place"], order["total"]) == (1, "Table 4", 211)
    assert order["status"] == "new" and order["is_paid"] is False

    [waiting] = place.orders()
    assert waiting["note"] == "No sugar"
    assert "token" not in waiting
    assert [(line["name"], line["quantity"]) for line in waiting["lines"]] == [
        ("Tea", 2), ("Chapati", 3),
    ]
    follow = f"{GUEST}/orders/{order['token']}"
    for status in ("cooking", "ready", "served"):
        ok(place.move(waiting["public_id"], status))
        assert ok(client.get(follow))["status"] == status
    assert place.orders() == []
    assert place.move(waiting["public_id"], "cooking").status_code == 409

    # It still has to be paid.
    [unpaid] = place.orders("unpaid")
    ok(
        place.call(
            "employee", "put", f"/restaurant/orders/{unpaid['public_id']}/paid",
            json={"paid": True},
        )
    )
    assert place.orders("unpaid") == []
    assert ok(client.get(follow))["is_paid"] is True


def test_the_server_decides_the_price(client):
    place = Restaurant(client)
    dish, table = place.dish(price=50), place.table()
    assert send(client, table, (dish, 2), total=1).status_code == 409
    ok(
        place.call(
            "manager", "put", f"/restaurant/menu/{dish['public_id']}",
            json={"section": "Food", "name": "Chapati", "price": 60},
        )
    )
    assert send(client, table, (dish, 2), total=100).status_code == 409
    order = ok(send(client, table, (dish, 2), total=120))
    # The bill keeps the old price and name, even when the dish is gone.
    ok(place.call("manager", "delete", f"/restaurant/menu/{dish['public_id']}"))
    kept = ok(client.get(f"{GUEST}/orders/{order['token']}"))
    assert kept["lines"] == [{"name": "Chapati", "price": 60, "quantity": 2}]


def test_sending_twice_orders_once(client):
    place = Restaurant(client)
    dish, table, other = place.dish(), place.table(), place.table("Table 2")
    body = order_body((dish, 1), total=50)
    path = f"{GUEST}/tables/{table['token']}/orders"
    first, again = (ok(client.post(path, json=body)) for _ in range(2))
    assert first["token"] == again["token"]
    assert len(place.orders()) == 1
    # Another table cannot read the first order by copying its key.
    assert (
        client.post(f"{GUEST}/tables/{other['token']}/orders", json=body).status_code
        == 409
    )


def test_what_a_guest_cannot_order(client):
    place, stranger = Restaurant(client), Restaurant(client, "s")
    dish, table = place.dish(), place.table()
    foreign = stranger.dish()
    assert send(client, table, (foreign, 1), total=50).status_code == 409
    assert send(client, table, total=0).status_code == 422
    assert send(client, table, (dish, 0), total=0).status_code == 422
    assert send(client, table, (dish, 1), (dish, 1), total=100).status_code == 422

    path = f"/restaurant/menu/{dish['public_id']}/available"
    ok(place.call("employee", "patch", path, json={"is_available": False}))
    assert "sold out" in send(client, table, (dish, 1), total=50).json()["detail"]
    ok(place.call("employee", "patch", path, json={"is_available": True}))

    closed = {"is_open": False, "currency": "KES", "payment_note": "Till 12"}
    ok(place.call("manager", "put", "/restaurant", json=closed))
    assert send(client, table, (dish, 1), total=50).status_code == 409
    page = ok(client.get(f"{GUEST}/tables/{table['token']}"))
    assert (page["is_open"], page["payment_note"]) == (False, "Till 12")


def test_one_table_cannot_fill_the_kitchen(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.restaurant_service.MAX_OPEN_ORDERS_PER_PLACE", 2
    )
    place = Restaurant(client)
    dish, table, other = place.dish(), place.table(), place.table("Table 2")
    results = [send(client, table, (dish, 1), total=50).status_code for _ in range(3)]
    assert results == [201, 201, 409]
    ok(send(client, other, (dish, 1), total=50))


def test_cancelling(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()
    first, second = (ok(send(client, table, (dish, 1), total=50)) for _ in range(2))
    cancel = f"{GUEST}/orders/{first['token']}/cancel"
    assert ok(client.post(cancel))["status"] == "cancelled"
    [waiting] = place.orders()
    ok(place.move(waiting["public_id"], "cooking"))
    assert client.post(f"{GUEST}/orders/{second['token']}/cancel").status_code == 409

    # A paid order cannot disappear.
    paid = f"/restaurant/orders/{waiting['public_id']}/paid"
    ok(place.call("employee", "put", paid, json={"paid": True}))
    assert place.move(waiting["public_id"], "cancelled").status_code == 409
    ok(place.call("employee", "put", paid, json={"paid": False}))
    ok(place.move(waiting["public_id"], "cancelled"))
    assert place.call("employee", "put", paid, json={"paid": True}).status_code == 409


def test_a_new_code_stops_the_old_one(client):
    place = Restaurant(client)
    table = place.table()
    path = f"/restaurant/tables/{table['public_id']}"
    changed = ok(place.call("manager", "post", f"{path}/new-code"))
    assert client.get(f"{GUEST}/tables/{table['token']}").status_code == 404
    ok(client.get(f"{GUEST}/tables/{changed['token']}"))
    ok(place.call("manager", "delete", path))
    assert client.get(f"{GUEST}/tables/{changed['token']}").status_code == 404
    assert client.get(f"{GUEST}/orders/nothing").status_code == 404
    # A public_id is not a secret, so it opens nothing.
    assert client.get(f"{GUEST}/tables/{table['public_id']}").status_code == 404


def test_a_deleted_restaurant_has_no_guest_pages(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()
    order = ok(send(client, table, (dish, 1), total=50))
    ok(place.call("owner", "delete"))
    assert client.get(f"{GUEST}/tables/{table['token']}").status_code == 404
    assert client.get(f"{GUEST}/orders/{order['token']}").status_code == 404


def test_what_each_role_can_do(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()
    order = ok(send(client, table, (dish, 1), total=50))
    [waiting] = place.orders()
    outsider = make_user(client, "outsider")
    place.users["outsider"] = outsider
    today = str(date.today())

    def codes(method, path, **kwargs):
        return place.statuses(method, path, **kwargs)

    managers = {"owner", "admin", "manager"}
    workers = managers | {"employee"}
    members = workers | {"viewer"}
    for allowed, method, path, extra in (
        (members, "get", "/restaurant", {}),
        (members, "get", "/restaurant/menu", {}),
        (members, "get", "/restaurant/orders", {}),
        (workers, "get", "/restaurant/tables", {}),
        (managers, "get", "/restaurant/report",
         {"params": {"start": today, "end": today}}),
        (workers, "patch", f"/restaurant/menu/{dish['public_id']}/available",
         {"json": {"is_available": True}}),
        (workers, "put", f"/restaurant/orders/{waiting['public_id']}/paid",
         {"json": {"paid": False}}),
        (managers, "put", f"/restaurant/tables/{table['public_id']}",
         {"json": {"name": "Table 1"}}),
        (managers, "put", "/restaurant", {"json": {"is_open": True, "currency": "KES"}}),
    ):
        for role, code in codes(method, path, **extra).items():
            assert (code == 200) is (role in allowed), (role, method, path, code)
            assert code in (200, 403, 404)
    assert order["number"] == 1


def test_the_kitchen_department_runs_the_kitchen(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()
    ok(send(client, table, (dish, 1), total=50))
    [waiting] = place.orders()
    assert place.move(waiting["public_id"], "cooking", "viewer").status_code == 403

    unit = ok(
        place.call("owner", "post", "/units", json={"name": "Jikoni", "function": "kitchen"})
    )
    members = f"/units/{unit['public_id']}/members"
    ok(
        place.call(
            "owner", "post", members, json={"user_id": place.users["viewer"]["id"]}
        )
    )
    ok(place.move(waiting["public_id"], "cooking", "viewer"))
    # Leading a department needs the employee role, so another person does that.
    new_dish = {"section": "Food", "name": "Ugali", "price": 20}
    assert place.call("viewer", "post", "/restaurant/menu", json=new_dish).status_code == 403
    assert place.call("employee", "post", "/restaurant/menu", json=new_dish).status_code == 403
    ok(
        place.call(
            "owner", "post", members,
            json={"user_id": place.users["employee"]["id"], "position": "head"},
        )
    )
    ok(place.call("employee", "post", "/restaurant/menu", json=new_dish))
    assert ok(place.call("employee", "get", "/restaurant"))["can_manage"] is True


def test_the_report_adds_up(client):
    place = Restaurant(client)
    tea, chapati, table = place.dish("Tea", 30), place.dish(), place.table()
    ok(send(client, table, (tea, 2), total=60))
    ok(send(client, table, (tea, 1), (chapati, 1), total=80))
    gone = ok(send(client, table, (chapati, 5), total=250))
    ok(client.post(f"{GUEST}/orders/{gone['token']}/cancel"))
    first = place.orders()[0]
    ok(
        place.call(
            "employee", "put", f"/restaurant/orders/{first['public_id']}/paid",
            json={"paid": True},
        )
    )
    today = str(date.today())
    result = ok(
        place.call(
            "manager", "get", "/restaurant/report",
            params={"start": today, "end": today},
        )
    )
    assert (result["orders"], result["cancelled"]) == (2, 1)
    assert (result["total"], result["paid"], result["unpaid"]) == (140, 60, 80)
    assert result["items"] == [
        {"name": "Tea", "quantity": 3, "total": 90},
        {"name": "Chapati", "quantity": 1, "total": 50},
    ]
    assert len(place.orders("day")) == 3


def test_names_must_be_different(client):
    place = Restaurant(client)
    place.dish()
    place.table()
    again = {"section": "Food", "name": "Chapati", "price": 10}
    assert place.call("manager", "post", "/restaurant/menu", json=again).status_code == 409
    names = {"names": ["Table 1"]}
    assert place.call("manager", "post", "/restaurant/tables", json=names).status_code == 409
    wrong = {"section": "Food", "name": "Free money", "price": -1}
    assert place.call("manager", "post", "/restaurant/menu", json=wrong).status_code == 422


def test_the_currency_is_fixed_after_the_first_order(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()

    def currency(code):
        return place.call(
            "manager", "put", "/restaurant", json={"is_open": True, "currency": code}
        ).status_code

    assert [currency("UGX"), currency("shilling")] == [200, 422]
    ok(send(client, table, (dish, 1), total=50))
    assert [currency("KES"), currency("UGX")] == [409, 200]


def test_other_organizations_have_no_restaurant(client):
    for kind in ("general", "hotel"):
        team = Team(client, kind[0], kind)
        assert team.call("owner", "get", "/restaurant").status_code == 404


def test_dashboard_and_first_steps(client):
    place = Restaurant(client)
    dish, table = place.dish(), place.table()
    ok(send(client, table, (dish, 1), total=50))
    numbers = ok(place.call("viewer", "get", "/dashboard"))["type_numbers"]
    assert {item["key"]: item["value"] for item in numbers} == {
        "orders_in_kitchen": 1, "orders_ready": 0, "orders_today": 1,
    }
    steps = ok(place.call("owner", "get", "/setup-checklist"))["steps"]
    done = {step["key"]: step["done"] for step in steps}
    assert done["dish"] and done["table"] and done["order"]


def test_guest_pages_have_a_limit(client, monkeypatch):
    from app.core.rate_limit import guest_read_limiter

    monkeypatch.setattr(guest_read_limiter, "max_calls", 2)
    codes = [client.get(f"{GUEST}/orders/guess{n}").status_code for n in range(3)]
    assert codes == [404, 404, 429]
    assert settings.RATE_LIMIT_GUEST_READ_PER_MINUTE > 100
