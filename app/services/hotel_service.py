"""Rules for a hotel stay, shared by the staff pages and the guest's own page."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.guest_links import new_guest_token
from app.core.organization_access import lock_organization
from app.models.hotel import (
    HotelBooking,
    HotelGuestSettings,
    HotelOrder,
    HotelRoom,
)
from app.models.organization import Organization
from app.models.restaurant import RestaurantOrder
from app.services.activity_log_service import ActivityLogService
from app.services.restaurant_service import OPEN_ORDERS, conflict


def guest_settings(db: Session, organization_id: UUID) -> HotelGuestSettings:
    """What guests may do in this hotel. Made the first time it is needed."""

    def find():
        return (
            db.query(HotelGuestSettings)
            .filter(HotelGuestSettings.organization_id == organization_id)
            .first()
        )

    settings = find()
    if settings is None:
        lock_organization(db, organization_id)
        settings = find()
        if settings is None:
            settings = HotelGuestSettings(organization_id=organization_id)
            db.add(settings)
        db.commit()
    return settings


def clashes(
    db: Session, check_in: date, check_out: date, exclude_id: int | None = None
):
    """Stays that need their room in these nights.

    A guest who has not left yet still blocks the room, even after the date
    they planned to leave.
    """
    query = db.query(HotelBooking).filter(
        HotelBooking.status.in_(["booked", "checked_in"]),
        HotelBooking.check_in < check_out,
        or_(
            HotelBooking.check_out > check_in,
            and_(
                HotelBooking.status == "checked_in",
                HotelBooking.check_out <= date.today(),
                check_in <= date.today(),
            ),
        ),
    )
    if exclude_id is not None:
        query = query.filter(HotelBooking.id != exclude_id)
    return query


def ensure_free(
    db: Session,
    room: HotelRoom,
    check_in: date,
    check_out: date,
    exclude_id: int | None = None,
) -> None:
    other = (
        clashes(db, check_in, check_out, exclude_id)
        .filter(HotelBooking.room_id == room.id)
        .first()
    )
    if other is not None:
        raise conflict(
            f"Room {room.number} is already booked from {other.check_in} "
            f"to {other.check_out}."
        )


# --- The bill ---------------------------------------------------------------


def nights(booking: HotelBooking) -> int:
    return (booking.check_out - booking.check_in).days


def food_totals(db: Session, booking_ids: list[int]) -> dict[int, Decimal]:
    """What each stay owes the kitchen."""
    return dict(
        db.query(RestaurantOrder.booking_id, func.sum(RestaurantOrder.total))
        .filter(
            RestaurantOrder.booking_id.in_(booking_ids),
            RestaurantOrder.status != "cancelled",
        )
        .group_by(RestaurantOrder.booking_id)
        .all()
    )


def bill(booking: HotelBooking, food: Decimal) -> dict:
    room = booking.nightly_price * nights(booking)
    if booking.status == "cancelled":
        room = Decimal(0)
    total = room + food
    return {
        "nights": nights(booking),
        "nightly_price": booking.nightly_price,
        "room": room,
        "food": food,
        "total": total,
        "paid": booking.amount_paid,
        "due": total - booking.amount_paid,
    }


def booking_bill(db: Session, booking: HotelBooking) -> dict:
    return bill(booking, food_totals(db, [booking.id]).get(booking.id, Decimal(0)))


# --- Arriving and leaving ---------------------------------------------------


def arrival_problem(booking: HotelBooking, *, by_guest: bool) -> str | None:
    """Why this guest cannot check in now, or None."""
    today = date.today()
    if booking.status != "booked":
        return "Only a booking that is waiting can be checked in."
    # Staff get one day of room, because the server may be in another time zone.
    if booking.check_in > today + timedelta(days=0 if by_guest else 1):
        if by_guest:
            return "You can check in on the day you arrive."
        return "It is too early. Change the dates of the booking first."
    if booking.check_out < today:
        if by_guest:
            return "These dates have passed. Please ask the hotel."
        return "These dates have passed. Change the booking first."
    if booking.room.housekeeping_status != "ready":
        if by_guest:
            return "Your room is still being prepared. Please try again soon."
        return f"Room {booking.room.number} is not ready yet."
    return None


def departure_problem(
    db: Session, booking: HotelBooking, *, by_guest: bool
) -> str | None:
    """Why this guest cannot check out now, or None."""
    if booking.status != "checked_in":
        return "This guest is not checked in."
    waiting = (
        db.query(HotelOrder.id)
        .filter(
            HotelOrder.booking_id == booking.id,
            HotelOrder.status.in_(["new", "in_progress"]),
        )
        .first()
        or db.query(RestaurantOrder.id)
        .filter(
            RestaurantOrder.booking_id == booking.id,
            RestaurantOrder.status.in_(OPEN_ORDERS),
        )
        .first()
    )
    if waiting:
        if by_guest:
            return "Something you ordered is still on its way."
        return "Deliver or cancel this guest's open orders first."
    if by_guest and booking_bill(db, booking)["due"] > 0:
        return "Please pay your bill first. The hotel marks it as paid."
    return None


def _log(db, organization: Organization, user_id, action, booking, description):
    ActivityLogService.log(
        db, organization.id, user_id, action, "booking", booking.id, description
    )


def start_stay(
    db: Session,
    organization: Organization,
    booking: HotelBooking,
    user_id: int | None = None,
) -> None:
    """Check in. Without a user, the guest does it. Lock the hotel first."""
    by_guest = user_id is None
    problem = arrival_problem(booking, by_guest=by_guest)
    if problem:
        raise conflict(problem)
    ensure_free(
        db,
        booking.room,
        min(booking.check_in, date.today()),
        booking.check_out,
        exclude_id=booking.id,
    )
    booking.status = "checked_in"
    booking.checked_in_at = datetime.now(timezone.utc)
    db.commit()
    _log(db, organization, user_id, "guest_checked_in", booking,
         f"Guest checked in to room {booking.room.number}"
         + (" with their link" if by_guest else ""))


def end_stay(
    db: Session,
    organization: Organization,
    booking: HotelBooking,
    user_id: int | None = None,
) -> None:
    by_guest = user_id is None
    problem = departure_problem(db, booking, by_guest=by_guest)
    if problem:
        raise conflict(problem)
    booking.status = "checked_out"
    booking.checked_out_at = datetime.now(timezone.utc)
    booking.room.housekeeping_status = "clean"
    booking.room.housekeeping_note = None
    db.commit()
    _log(db, organization, user_id, "guest_checked_out", booking,
         f"Guest checked out of room {booking.room.number}"
         + (" with their link" if by_guest else ""))


def cancel_stay(
    db: Session,
    organization: Organization,
    booking: HotelBooking,
    user_id: int | None = None,
) -> None:
    if booking.status != "booked":
        raise conflict("Only a booking that is waiting can be cancelled.")
    booking.status = "cancelled"
    db.commit()
    _log(db, organization, user_id, "booking_cancelled", booking,
         f"Cancelled booking for room {booking.room.number}")


def guest_link(db: Session, booking: HotelBooking, *, new: bool = False) -> str:
    """The secret part of the guest's own page. ``new`` stops the old link."""
    if new or booking.guest_token is None:
        booking.guest_token = new_guest_token()
        db.commit()
    return booking.guest_token
