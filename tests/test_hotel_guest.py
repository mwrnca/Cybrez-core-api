"""A hotel guest does everything with a link: book, arrive, order, pay, leave."""
import uuid
from datetime import date, timedelta

import pytest

from tests.helpers import API, Team, ok
from tests.test_hotel import MANAGERS_ONLY, act, body, book, day
from tests.test_restaurant import GUEST, Restaurant, order_body, send

pytestmark = pytest.mark.usefixtures("many_accounts")

SETTINGS = {"online_booking": True, "self_check_in": True, "currency": "KES"}


class Hotel(Team):
    def __init__(self, client, prefix="h"):
        super().__init__(client, prefix, "hotel")

    def room(self, number="101", price=1000, capacity=2, type_name=None):
        types = ok(self.call("viewer", "get", "/hotel/room-types"))
        name = type_name or f"Type {number}"
        kind = next((item for item in types if item["name"] == name), None) or ok(
            self.call(
                "manager", "post", "/hotel/room-types",
                json={"name": name, "capacity": capacity, "nightly_price": price},
            )
        )
        room = {"number": number, "room_type_id": kind["public_id"]}
        return ok(self.call("manager", "post", "/hotel/rooms", json=room))

    def link(self, booking, **params):
        path = f"/hotel/bookings/{booking['public_id']}/guest-link"
        token = ok(self.call("employee", "post", path, params=params))["token"]
        return f"{GUEST}/stays/{token}"

    def settings(self, **values):
        return ok(
            self.call("manager", "put", "/hotel/guest-settings",
                      json={**SETTINGS, **values})
        )

    def restaurant(self, kind="own", who="owner", **values):
        return self.call(who, "put", "/hotel/restaurant", json={"kind": kind, **values})

    def pay(self, booking, amount):
        return ok(
            self.call(
                "employee", "put", f"/hotel/bookings/{booking['public_id']}/paid",
                json={"amount_paid": amount},
            )
        )


def test_a_whole_stay_without_the_front_desk(client):
    hotel = Hotel(client)
    hotel.room()
    page = hotel.settings(arrival_note="Key in box 7", payment_note="Till 5")
    ok(hotel.restaurant())
    dish = ok(
        hotel.call(
            "manager", "post", "/restaurant/menu",
            json={"section": "Food", "name": "Pilau", "price": 300},
        )
    )
    door = f"{GUEST}/hotels/{page['token']}"
    dates = {"check_in": day(0), "check_out": day(2)}

    # Book.
    [free] = ok(client.get(door, params=dates))["room_types"]
    assert (free["name"], free["nightly_price"]) == ("Type 101", 1000)
    booked = ok(
        client.post(
            f"{door}/bookings",
            json={
                "room_type_id": free["public_id"], "guest_name": "Amina",
                "guest_phone": "+254 700 111222", **dates,
            },
        )
    )
    assert ok(client.get(door, params=dates))["room_types"] == []
    stay = f"{GUEST}/stays/{booked['token']}"

    # Arrive.
    before = ok(client.get(stay))
    assert (before["status"], before["arrival_note"]) == ("booked", None)
    assert before["check_in_problem"] is None
    order = order_body((dish, 2), total=600)
    assert client.post(f"{stay}/orders", json=order).status_code == 409
    inside = ok(client.post(f"{stay}/check-in"))
    assert (inside["status"], inside["arrival_note"]) == ("checked_in", "Key in box 7")

    # Eat, and ask for something.
    sent = ok(client.post(f"{stay}/orders", json=order))
    assert (sent["place"], sent["on_room_bill"]) == ("Room 101", True)
    ok(client.post(f"{stay}/requests", json={"category": "request", "details": "Towel"}))
    [request] = ok(hotel.call("employee", "get", "/hotel/orders"))
    assert (request["details"], request["room_number"]) == ("Towel", "101")
    assert client.post(f"{stay}/check-out").status_code == 409  # still on its way
    ok(
        hotel.call(
            "employee", "patch", f"/hotel/orders/{request['public_id']}",
            json={"status": "cancelled"},
        )
    )
    [waiting] = ok(hotel.call("employee", "get", "/restaurant/orders"))
    path = f"/restaurant/orders/{waiting['public_id']}"
    # The hotel takes this money, not the restaurant.
    paid = hotel.call("employee", "put", f"{path}/paid", json={"paid": True})
    assert paid.status_code == 409
    for status in ("cooking", "ready", "served"):
        assert act(hotel, booking_of(hotel), "check-out").status_code == 409
        ok(hotel.call("employee", "patch", path, json={"status": status}))

    # Pay, and leave.
    now = ok(client.get(stay))
    assert (now["bill"]["room"], now["bill"]["food"], now["bill"]["due"]) == (
        2000, 600, 2600,
    )
    assert "pay" in now["check_out_problem"]
    assert client.post(f"{stay}/check-out").status_code == 409
    assert hotel.pay(booking_of(hotel), 2600)["bill"]["due"] == 0
    left = ok(client.post(f"{stay}/check-out"))
    assert (left["status"], left["arrival_note"]) == ("checked_out", None)
    assert client.post(f"{stay}/orders", json=order_body((dish, 1), total=300)).status_code == 409
    assert client.post(
        f"{stay}/requests", json={"category": "request", "details": "Soap"}
    ).status_code == 409
    [room] = ok(hotel.call("viewer", "get", "/hotel/rooms"))
    assert (room["occupied"], room["housekeeping_status"]) == (False, "clean")


def booking_of(hotel):
    [booking] = ok(
        hotel.call(
            "employee", "get", "/hotel/bookings", params={"start": day(0), "end": day(5)}
        )
    )
    return booking


def test_when_a_guest_cannot_check_in(client):
    hotel = Hotel(client)
    room = hotel.room()
    later = hotel.link(ok(book(hotel, room, 1, 3)))
    # Staff may be one day early, a guest may not.
    assert client.post(f"{later}/check-in").status_code == 409
    today = hotel.link(ok(book(hotel, room, 0, 1)))
    hotel.settings(self_check_in=False)
    assert client.post(f"{today}/check-in").status_code == 409
    hotel.settings()
    path = f"/hotel/rooms/{room['public_id']}/housekeeping"
    ok(hotel.call("employee", "patch", path, json={"status": "clean"}))
    page = ok(client.get(today))
    assert "prepared" in page["check_in_problem"]
    assert client.post(f"{today}/check-in").status_code == 409
    assert ok(client.post(f"{today}/cancel"))["status"] == "cancelled"
    assert client.post(f"{today}/check-in").status_code == 409


def test_staff_links(client, db):
    from app.models.hotel import HotelBooking

    hotel = Hotel(client)
    booking = ok(book(hotel, hotel.room()))
    assert "guest_token" not in booking
    old = hotel.link(booking)
    assert hotel.link(booking) == old
    new = hotel.link(booking, new=True)
    assert client.get(old).status_code == 404
    assert "guest_phone" not in ok(client.get(new))
    path = f"/hotel/bookings/{booking['public_id']}/guest-link"
    assert hotel.call("viewer", "post", path).status_code == 403

    # A booking from before this feature gets its link when it is needed.
    db.query(HotelBooking).update({"guest_token": None})
    db.commit()
    ok(client.get(hotel.link(booking)))


def test_booking_online_has_rules(client):
    hotel = Hotel(client)
    hotel.room(number="1", type_name="Double")
    hotel.room(number="2", type_name="Double")
    token = ok(hotel.call("viewer", "get", "/hotel/guest-settings"))["token"]
    door = f"{GUEST}/hotels/{token}"
    dates = {"check_in": day(1), "check_out": day(2)}
    # Off until the owner wants it.
    closed = ok(client.get(door, params=dates))
    assert (closed["online_booking"], closed["room_types"]) == (False, [])
    kind = ok(hotel.call("viewer", "get", "/hotel/room-types"))[0]["public_id"]

    def request(start=1, end=2, phone="0700 111222", **values):
        from app.core.rate_limit import guest_booking_limiter

        guest_booking_limiter.clear()
        return client.post(
            f"{door}/bookings",
            json={
                "room_type_id": kind, "guest_name": "B", "guest_phone": phone,
                "check_in": day(start), "check_out": day(end), **values,
            },
        ).status_code

    assert request() == 409
    hotel.settings()
    assert [request(-1, 1), request(1, 40), request(400, 401)] == [400, 400, 400]
    assert [request(2, 2), request(phone="call me"), request(guests=3)] == [422, 422, 400]
    assert request(room_type_id=str(uuid.uuid4())) == 404
    # Two rooms, so two guests. Then it is full.
    assert [request(phone=f"07001112{n}") for n in (20, 21, 22)] == [201, 201, 409]
    # One phone cannot hold the whole hotel, however it is written.
    assert [request(5, 6), request(6, 7), request(7, 8, phone="+254700111222"),
            request(8, 9)] == [201, 201, 201, 409]


def test_booking_online_is_limited(client):
    token = ok(Hotel(client).call("viewer", "get", "/hotel/guest-settings"))["token"]
    codes = [
        client.post(f"{GUEST}/hotels/{token}/bookings", json={}).status_code
        for _ in range(6)
    ]
    assert codes[-1] == 429


def test_a_hotel_and_a_restaurant_work_together(client):
    hotel, place = Hotel(client), Restaurant(client)
    dish, table = place.dish("Pilau", 300), place.table("Table 4")
    linked = {"kind": "linked", "organization_id": place.id}
    # The hotel's owner must also run the restaurant.
    assert hotel.restaurant(**linked).status_code == 404
    place.add("hotelowner", hotel.users["owner"], "manager")
    assert hotel.restaurant(**linked).status_code == 404
    ok(
        place.call(
            "owner", "patch", f"/members/{hotel.users['owner']['id']}",
            json={"role": "admin"},
        )
    )
    choices = ok(hotel.call("owner", "get", "/hotel/restaurant-choices"))
    assert [item["name"] for item in choices] == ["rorg"]
    chosen = ok(hotel.restaurant(**linked))["restaurant"]
    assert (chosen["name"], chosen["is_own"]) == ("rorg", False)

    booking = ok(book(hotel, hotel.room()))
    stay = hotel.link(booking)
    ok(client.post(f"{stay}/check-in"))
    menu = ok(client.get(f"{stay}/menu"))
    assert menu["restaurant_name"] == "rorg"
    assert menu["tables"] == [{"public_id": table["public_id"], "name": "Table 4"}]
    ok(client.post(f"{stay}/orders", json=order_body((dish, 1), total=300)))
    ok(
        client.post(
            f"{stay}/orders",
            json=order_body((dish, 2), total=600, table_id=table["public_id"]),
        )
    )
    # A guest from outside, at the same table.
    ok(send(client, table, (dish, 1), total=300))
    orders = place.orders()
    assert [(order["place"], order["on_room_bill"]) for order in orders] == [
        ("Room 101, horg", True), ("Table 4 (room 101), horg", True), ("Table 4", False),
    ]
    assert ok(client.get(stay))["bill"]["food"] == 900
    ok(place.move(orders[0]["public_id"], "cancelled"))
    assert booking_of(hotel)["bill"]["food"] == 600
    today = str(date.today())
    report = ok(
        place.call(
            "manager", "get", "/restaurant/report", params={"start": today, "end": today}
        )
    )
    assert (report["on_room_bills"], report["unpaid"]) == (600, 300)
    # The hotel itself has no kitchen page.
    assert hotel.call("owner", "get", "/restaurant").status_code == 404

    # Both sides can stop. What was ordered stays on the bill.
    [connected] = ok(place.call("viewer", "get", "/restaurant"))["connected_hotels"]
    stop = f"/restaurant/hotels/{connected['organization_id']}"
    assert place.call("manager", "delete", stop).status_code == 403
    ok(place.call("admin", "delete", stop))
    page = ok(client.get(stay))
    assert (page["restaurant"], page["bill"]["food"]) == (None, 600)
    assert client.get(f"{stay}/menu").status_code == 409


def test_both_need_the_same_currency(client):
    hotel, place = Hotel(client), Restaurant(client)
    place.add("hotelowner", hotel.users["owner"], "admin")
    hotel.settings(currency="USD")
    linked = {"kind": "linked", "organization_id": place.id}
    assert hotel.restaurant(**linked).status_code == 409
    hotel.settings(currency="KES")
    ok(hotel.restaurant(**linked))
    for team, path, extra in (
        (hotel, "/hotel/guest-settings", SETTINGS),
        (place, "/restaurant", {"is_open": True}),
    ):
        changed = team.call("manager", "put", path, json={**extra, "currency": "USD"})
        assert changed.status_code == 409


def test_switching_the_own_restaurant_off_closes_its_tables(client):
    hotel = Hotel(client)
    assert hotel.restaurant(who="manager").status_code == 403
    ok(hotel.restaurant())
    table = ok(
        hotel.call("manager", "post", "/restaurant/tables", json={"names": ["T1"]})
    )[0]
    ok(client.get(f"{GUEST}/tables/{table['token']}"))
    ok(hotel.restaurant("none"))
    assert client.get(f"{GUEST}/tables/{table['token']}").status_code == 404
    assert hotel.call("owner", "get", "/restaurant").status_code == 404
    # Nothing is lost when it is switched on again.
    ok(hotel.restaurant())
    ok(client.get(f"{GUEST}/tables/{table['token']}"))


def test_the_price_is_that_of_the_booking_day(client):
    hotel = Hotel(client)
    room, better = hotel.room(), hotel.room("201", price=5000)
    booking = ok(book(hotel, room, 0, 2))
    kind = f"/hotel/room-types/{room['room_type_public_id']}"
    ok(
        hotel.call(
            "manager", "put", kind,
            json={"name": "Type 101", "capacity": 2, "nightly_price": 9000},
        )
    )
    path = f"/hotel/bookings/{booking['public_id']}"
    longer = ok(hotel.call("employee", "put", path, json=body(room, 0, 3)))
    assert longer["bill"]["total"] == 3000
    moved = ok(hotel.call("employee", "put", path, json=body(better, 0, 3)))
    assert moved["bill"]["total"] == 15000
    assert ok(act(hotel, booking, "cancel"))["bill"]["total"] == 0


def test_a_guest_cannot_ask_without_end(client):
    hotel = Hotel(client)
    stay = hotel.link(ok(book(hotel, hotel.room())))
    ok(client.post(f"{stay}/check-in"))
    ask = {"category": "request", "details": "Water"}
    codes = [client.post(f"{stay}/requests", json=ask).status_code for _ in range(11)]
    assert codes == [201] * 10 + [409]


def test_who_may_change_the_guest_settings(client):
    hotel = Hotel(client)
    codes = hotel.statuses("put", "/hotel/guest-settings", json=SETTINGS)
    assert codes == {
        role: 200 if code == 201 else code for role, code in MANAGERS_ONLY.items()
    }
    assert client.get(f"{API}/organizations/{hotel.id}/hotel/guest-settings").status_code == 401
    booking = ok(book(hotel, hotel.room()))
    paid = f"/hotel/bookings/{booking['public_id']}/paid"
    assert hotel.call("viewer", "put", paid, json={"amount_paid": 1}).status_code == 403
    assert hotel.call("employee", "put", paid, json={"amount_paid": -1}).status_code == 422


def test_a_late_guest_still_blocks_online_booking(client, db):
    from app.models.hotel import HotelBooking

    hotel = Hotel(client)
    booking = ok(book(hotel, hotel.room(), 0, 1))
    ok(act(hotel, booking, "check-in"))
    record = db.query(HotelBooking).one()
    record.check_in = date.today() - timedelta(days=3)
    record.check_out = date.today() - timedelta(days=1)
    db.commit()
    door = f"{GUEST}/hotels/{hotel.settings()['token']}"
    dates = {"check_in": day(0), "check_out": day(1)}
    assert ok(client.get(door, params=dates))["room_types"] == []
