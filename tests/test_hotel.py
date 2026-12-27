"""Hotel module: rooms, bookings, housekeeping and guest orders."""
from datetime import date, timedelta

import pytest

from tests.helpers import Team, ok

pytestmark = pytest.mark.usefixtures("many_accounts")

STAFF_ONLY = {"owner": 201, "admin": 201, "manager": 201, "employee": 201, "viewer": 403}
MANAGERS_ONLY = {**STAFF_ONLY, "employee": 403}


def day(offset):
    return str(date.today() + timedelta(days=offset))


def make_room(hotel, number="101", capacity=2):
    room_type = ok(
        hotel.call(
            "manager", "post", "/hotel/room-types",
            json={"name": f"Type {number}", "capacity": capacity},
        )
    )
    return ok(
        hotel.call(
            "manager", "post", "/hotel/rooms",
            json={"number": number, "room_type_id": room_type["public_id"]},
        )
    )


def body(room, start=0, end=2, **values):
    return {
        "room_id": room["public_id"],
        "guest_name": "Amina",
        "guest_phone": "0700",
        "check_in": day(start),
        "check_out": day(end),
        **values,
    }


def book(hotel, room, start=0, end=2, **values):
    return hotel.call(
        "employee", "post", "/hotel/bookings", json=body(room, start, end, **values)
    )


def act(hotel, booking, action, who="employee"):
    return hotel.call(who, "post", f"/hotel/bookings/{booking['public_id']}/{action}")


def housekeeping(hotel, room):
    rooms = ok(hotel.call("viewer", "get", "/hotel/rooms"))
    return next(r for r in rooms if r["public_id"] == room["public_id"])


def test_double_booking_is_blocked(client):
    hotel = Team(client, "h", "hotel")
    room, other = make_room(hotel), make_room(hotel, "102")
    first = ok(book(hotel, room, 5, 8))
    for start, end in ((5, 8), (4, 6), (7, 9), (6, 7), (1, 20)):
        assert book(hotel, room, start, end).status_code == 409, (start, end)
    # The next guest may arrive on the day the last one leaves.
    after = ok(book(hotel, room, 8, 9))
    ok(book(hotel, room, 3, 5))
    ok(book(hotel, other, 5, 8))

    path = f"/hotel/bookings/{after['public_id']}"
    move = body(room, 7, 9)
    assert hotel.call("employee", "put", path, json=move).status_code == 409
    ok(act(hotel, first, "cancel"))
    ok(hotel.call("employee", "put", path, json=move))
    assert book(hotel, room, 7, 8).status_code == 409


def test_booking_rules(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel, capacity=2)
    assert book(hotel, room, 3, 3).status_code == 422
    assert book(hotel, room, 3, 2).status_code == 422
    assert book(hotel, room, guests=3).status_code == 400
    assert book(hotel, room, guests=0).status_code == 422
    assert book(hotel, room, guest_name="  ").status_code == 422


def test_check_in_and_check_out_flow(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    booking = ok(book(hotel, room, 0, 2))
    assert act(hotel, booking, "check-out").status_code == 409
    assert ok(act(hotel, booking, "check-in"))["status"] == "checked_in"
    assert act(hotel, booking, "check-in").status_code == 409
    assert act(hotel, booking, "cancel").status_code == 409
    assert housekeeping(hotel, room)["occupied"] is True

    # A guest inside can stay longer, but cannot be moved by editing.
    path = f"/hotel/bookings/{booking['public_id']}"
    ok(hotel.call("employee", "put", path, json=body(room, 0, 4)))
    assert hotel.call("employee", "put", path, json=body(room, 1, 4)).status_code == 409

    assert ok(act(hotel, booking, "check-out"))["status"] == "checked_out"
    after = housekeeping(hotel, room)
    assert (after["occupied"], after["housekeeping_status"]) == (False, "clean")
    assert hotel.call("employee", "put", path, json=body(room)).status_code == 409

    # Leaving early frees the nights, but the room must be ready first.
    following = ok(book(hotel, room, 0, 2))
    assert act(hotel, following, "check-in").status_code == 409
    for step in ("inspect", "ready"):
        ok(
            hotel.call(
                "employee", "patch", f"/hotel/rooms/{room['public_id']}/housekeeping",
                json={"status": step},
            )
        )
    ok(act(hotel, following, "check-in"))


def test_check_in_only_around_the_booked_days(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    assert act(hotel, ok(book(hotel, room, 5, 6)), "check-in").status_code == 409
    assert act(hotel, ok(book(hotel, room, -5, -3)), "check-in").status_code == 409


def test_a_guest_who_has_not_left_still_blocks_the_room(client, db):
    from app.models.hotel import HotelBooking

    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    booking = ok(book(hotel, room, 0, 1))
    ok(act(hotel, booking, "check-in"))
    record = db.query(HotelBooking).one()
    record.check_in = date.today() - timedelta(days=4)
    record.check_out = date.today() - timedelta(days=1)
    db.commit()
    assert book(hotel, room, 0, 2).status_code == 409
    ok(book(hotel, room, 1, 2))
    # The late guest is always in the list, whatever days you look at.
    listed = ok(
        hotel.call(
            "viewer", "get", "/hotel/bookings", params={"start": day(30), "end": day(31)}
        )
    )
    assert [item["public_id"] for item in listed] == [booking["public_id"]]


def test_housekeeping_steps(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    path = f"/hotel/rooms/{room['public_id']}/housekeeping"

    def move(status, who="employee"):
        return hotel.call(who, "patch", path, json={"status": status}).status_code

    assert move("clean", "viewer") == 403
    assert move("inspect") == 409
    assert [move(s) for s in ("clean", "ready", "inspect", "clean", "inspect", "ready")] == [
        200, 409, 200, 200, 200, 200,
    ]
    assert move("dirty") == 422


def test_guest_orders(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    booking = ok(book(hotel, room))
    order_body = {
        "booking_id": booking["public_id"], "category": "food", "details": "Tea",
    }

    def order(who="employee"):
        return hotel.call(who, "post", "/hotel/orders", json=order_body)

    assert order().status_code == 409  # not checked in yet
    ok(act(hotel, booking, "check-in"))
    created = ok(order())
    assert order("viewer").status_code == 403
    path = f"/hotel/orders/{created['public_id']}"

    def move(status, who="employee"):
        return hotel.call(who, "patch", path, json={"status": status}).status_code

    assert move("delivered") == 409
    assert act(hotel, booking, "check-out").status_code == 409  # order still open
    assert move("in_progress", "viewer") == 403
    assert [move("in_progress"), move("delivered"), move("cancelled")] == [200, 200, 409]
    assert ok(hotel.call("viewer", "get", "/hotel/orders")) == []
    every = {"open_only": False}
    assert len(ok(hotel.call("viewer", "get", "/hotel/orders", params=every))) == 1
    ok(act(hotel, booking, "check-out"))


def test_what_each_role_can_do(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    for index, (role, expected) in enumerate(MANAGERS_ONLY.items()):
        response = hotel.call(
            role, "post", "/hotel/room-types", json={"name": f"T{index}", "capacity": 1}
        )
        assert response.status_code == expected, role
        response = hotel.call(
            role, "post", "/hotel/rooms",
            json={"number": f"N{index}", "room_type_id": room["room_type_public_id"]},
        )
        assert response.status_code == expected, role
    for index, (role, expected) in enumerate(STAFF_ONLY.items()):
        response = hotel.call(
            role, "post", "/hotel/bookings", json=body(room, index * 2, index * 2 + 1)
        )
        assert response.status_code == expected, role

    days = {"start": day(0), "end": day(20)}
    seen = ok(hotel.call("viewer", "get", "/hotel/bookings", params=days))
    assert {item["guest_phone"] for item in seen} == {None}
    seen = ok(hotel.call("employee", "get", "/hotel/bookings", params=days))
    assert {item["guest_phone"] for item in seen} == {"0700"}

    same = {"number": "101", "room_type_id": room["room_type_public_id"]}
    assert hotel.call("owner", "post", "/hotel/rooms", json=same).status_code == 409
    room_path = f"/hotel/rooms/{room['public_id']}"
    assert hotel.call("owner", "delete", room_path).status_code == 409
    type_path = f"/hotel/room-types/{room['room_type_public_id']}"
    assert hotel.call("owner", "delete", type_path).status_code == 409


def test_other_organizations_see_and_change_nothing(client):
    hotel, rival = Team(client, "h", "hotel"), Team(client, "r", "hotel")
    shop = Team(client, "s")
    room = make_room(hotel)
    booking = ok(book(hotel, room))
    ok(act(hotel, booking, "check-in"))
    order = ok(
        hotel.call(
            "employee", "post", "/hotel/orders",
            json={"booking_id": booking["public_id"], "category": "food", "details": "x"},
        )
    )
    days = f"?start={day(0)}&end={day(5)}"
    room_path = f"/hotel/rooms/{room['public_id']}"
    type_path = f"/hotel/room-types/{room['room_type_public_id']}"
    booking_path = f"/hotel/bookings/{booking['public_id']}"
    new_room = {"number": "9", "room_type_id": room["room_type_public_id"]}
    calls = [
        ("get", "/hotel/room-types", None),
        ("get", "/hotel/rooms", None),
        ("get", f"/hotel/bookings{days}", None),
        ("get", "/hotel/orders", None),
        ("post", "/hotel/rooms", new_room),
        ("post", "/hotel/bookings", body(room, 9, 10)),
        ("post", "/hotel/orders",
         {"booking_id": booking["public_id"], "category": "food", "details": "x"}),
        ("put", type_path, {"name": "x", "capacity": 1}),
        ("delete", type_path, None),
        ("put", room_path, new_room),
        ("delete", room_path, None),
        ("patch", f"{room_path}/housekeeping", {"status": "clean"}),
        ("put", booking_path, body(room)),
        ("post", f"{booking_path}/check-in", None),
        ("post", f"{booking_path}/check-out", None),
        ("post", f"{booking_path}/cancel", None),
        ("patch", f"/hotel/orders/{order['public_id']}", {"status": "cancelled"}),
    ]
    for method, path, data in calls:
        extra = {"json": data} if data else {}
        # Straight into the other hotel.
        assert rival.call("owner", method, hotel.url + path, **extra).status_code == 403, path
        # Through their own hotel, with the other hotel's record.
        own = rival.call("owner", method, path, **extra)
        if method == "get":
            assert own.json() == [], path
        else:
            assert own.status_code == 404, path
        # Organizations that are not hotels have no hotel pages.
        assert shop.call("owner", method, path, **extra).status_code == 404, path


def test_hotel_dashboard_and_setup(client):
    hotel = Team(client, "h", "hotel")
    room = make_room(hotel)
    ok(book(hotel, room))
    numbers = ok(hotel.call("viewer", "get", "/dashboard"))["type_numbers"]
    assert {n["key"]: n["value"] for n in numbers} == {
        "rooms_booked": 1, "arrivals_today": 1, "rooms_to_prepare": 0,
    }
    steps = ok(hotel.call("owner", "get", "/setup-checklist"))["steps"]
    done = {step["key"] for step in steps if step["done"]}
    assert {"room_type", "room", "booking", "members"} <= done
