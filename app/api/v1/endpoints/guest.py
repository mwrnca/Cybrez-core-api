"""Pages for guests, without an account.

The long secret in the address is the only key, so:
* it opens one table, one order, one stay or one hotel page, nothing else;
* a wrong or old one always answers "not found";
* every address has a limit per minute.
"""
import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.core.organization_access import find_record, lock_organization
from app.core.rate_limit import (
    guest_booking_limiter,
    guest_read_limiter,
    guest_write_limiter,
    ip_rate_limit,
)
from app.database.session import get_db
from app.models.hotel import (
    HotelBooking,
    HotelGuestSettings,
    HotelOrder,
    HotelRoom,
    HotelRoomType,
)
from app.models.organization import Organization
from app.models.restaurant import Restaurant, RestaurantOrder, RestaurantTable
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.guest import (
    HotelPage,
    OnlineBookingInput,
    StayLink,
    StayMenu,
    StayOrderInput,
    StayPage,
    StayPlace,
    StayRequestInput,
    StayRestaurant,
)
from app.schemas.restaurant import GuestOrderInput, GuestOrderResponse, GuestTablePage
from app.services.activity_log_service import ActivityLogService
from app.services.hotel_service import (
    arrival_problem,
    booking_bill,
    cancel_stay,
    clashes,
    departure_problem,
    end_stay,
    guest_settings,
    start_stay,
)
from app.services.restaurant_service import (
    active_restaurant,
    conflict,
    guest_menu,
    guest_order,
    hotel_kitchen,
    place_order,
)

router = APIRouter(prefix="/guest", tags=["Guest"])

READ = [Depends(ip_rate_limit(guest_read_limiter))]
WRITE = [Depends(ip_rate_limit(guest_write_limiter))]
BOOK = [Depends(ip_rate_limit(guest_booking_limiter))]

MAX_NIGHTS = 30
MAX_DAYS_AHEAD = 365
MAX_BOOKINGS_PER_PHONE = 3
MAX_OPEN_REQUESTS = 10


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="This link does not work any more.",
    )


def _organization(db: Session, public_id, kind: str | None = None) -> Organization:
    organization = OrganizationRepository.get_by_public_id(db, public_id)
    if organization is None or (kind and organization.organization_type != kind):
        raise _not_found()
    return organization


# --- At a table -------------------------------------------------------------


def _table(db: Session, token: str) -> tuple[RestaurantTable, Organization, Restaurant]:
    table = db.query(RestaurantTable).filter(RestaurantTable.token == token).first()
    if table is None:
        raise _not_found()
    organization = _organization(db, table.organization_id)
    restaurant = active_restaurant(db, organization)
    if restaurant is None:
        raise _not_found()
    return table, organization, restaurant


@router.get("/tables/{token}", response_model=GuestTablePage, dependencies=READ)
def open_table(token: str, db: Session = Depends(get_db)):
    table, organization, restaurant = _table(db, token)
    menu = guest_menu(db, organization, restaurant)
    return GuestTablePage(table_name=table.name, **menu.model_dump())


@router.post(
    "/tables/{token}/orders",
    response_model=GuestOrderResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=WRITE,
)
def order_at_table(token: str, data: GuestOrderInput, db: Session = Depends(get_db)):
    table, organization, restaurant = _table(db, token)
    order = place_order(
        db, organization, restaurant, data, place=table.name, table=table
    )
    return guest_order(db, order, organization)


def _order(db: Session, token: str) -> tuple[RestaurantOrder, Organization]:
    order = db.query(RestaurantOrder).filter(RestaurantOrder.token == token).first()
    if order is None:
        raise _not_found()
    return order, _organization(db, order.organization_id)


@router.get("/orders/{token}", response_model=GuestOrderResponse, dependencies=READ)
def follow_order(token: str, db: Session = Depends(get_db)):
    return guest_order(db, *_order(db, token))


@router.post(
    "/orders/{token}/cancel", response_model=GuestOrderResponse, dependencies=WRITE
)
def cancel_order(token: str, db: Session = Depends(get_db)):
    """Only until the kitchen starts."""
    order, organization = _order(db, token)
    lock_organization(db, organization.public_id)
    db.refresh(order)
    if order.status != "new" or order.is_paid:
        raise conflict("The kitchen has already started. Please ask someone there.")
    order.status = "cancelled"
    db.commit()
    ActivityLogService.log(
        db, organization.id, None, "restaurant_order_updated", "restaurant_order",
        order.id, f"The guest cancelled order {order.number}",
    )
    return guest_order(db, order, organization)


# --- During a hotel stay ----------------------------------------------------


def _stay(
    db: Session, token: str, *, lock: bool = False
) -> tuple[HotelBooking, Organization]:
    booking = db.query(HotelBooking).filter(HotelBooking.guest_token == token).first()
    if booking is None:
        raise _not_found()
    organization = _organization(db, booking.organization_id, "hotel")
    if lock:
        lock_organization(db, organization.public_id)
        db.refresh(booking)
    return booking, organization


def _stay_page(
    db: Session, booking: HotelBooking, organization: Organization
) -> StayPage:
    settings = guest_settings(db, organization.public_id)
    kitchen = hotel_kitchen(db, settings)
    orders = (
        db.query(RestaurantOrder)
        .options(selectinload(RestaurantOrder.lines))
        .filter(RestaurantOrder.booking_id == booking.id)
        .order_by(RestaurantOrder.id.desc())
        .all()
    )
    # A hotel can change its restaurant during a stay.
    kitchens = {
        item.public_id: item
        for item in db.query(Organization).filter(
            Organization.public_id.in_({order.organization_id for order in orders})
        )
    }
    requests = (
        db.query(HotelOrder)
        .filter(HotelOrder.booking_id == booking.id)
        .order_by(HotelOrder.id.desc())
        .all()
    )
    return StayPage(
        hotel_name=organization.name,
        guest_name=booking.guest_name,
        room_number=booking.room.number,
        room_type=booking.room.room_type.name,
        check_in=booking.check_in,
        check_out=booking.check_out,
        guests=booking.guests,
        status=booking.status,
        self_check_in=settings.self_check_in,
        check_in_problem=arrival_problem(booking, by_guest=True),
        check_out_problem=departure_problem(db, booking, by_guest=True),
        arrival_note=(
            settings.arrival_note if booking.status == "checked_in" else None
        ),
        payment_note=settings.payment_note,
        currency=organization.currency,
        bill=booking_bill(db, booking),
        restaurant=kitchen
        and StayRestaurant(name=kitchen[0].name, is_open=kitchen[1].is_open),
        orders=[
            guest_order(db, order, kitchens[order.organization_id]) for order in orders
        ],
        requests=requests,
    )


@router.get("/stays/{token}", response_model=StayPage, dependencies=READ)
def open_stay(token: str, db: Session = Depends(get_db)):
    return _stay_page(db, *_stay(db, token))


@router.post("/stays/{token}/check-in", response_model=StayPage, dependencies=WRITE)
def guest_check_in(token: str, db: Session = Depends(get_db)):
    booking, organization = _stay(db, token)
    if not guest_settings(db, organization.public_id).self_check_in:
        raise conflict("Please check in at the front desk.")
    booking, organization = _stay(db, token, lock=True)
    start_stay(db, organization, booking)
    return _stay_page(db, booking, organization)


@router.post("/stays/{token}/check-out", response_model=StayPage, dependencies=WRITE)
def guest_check_out(token: str, db: Session = Depends(get_db)):
    booking, organization = _stay(db, token)
    if not guest_settings(db, organization.public_id).self_check_in:
        raise conflict("Please check out at the front desk.")
    booking, organization = _stay(db, token, lock=True)
    end_stay(db, organization, booking)
    return _stay_page(db, booking, organization)


@router.post("/stays/{token}/cancel", response_model=StayPage, dependencies=WRITE)
def guest_cancel(token: str, db: Session = Depends(get_db)):
    booking, organization = _stay(db, token, lock=True)
    cancel_stay(db, organization, booking)
    return _stay_page(db, booking, organization)


def _stay_kitchen(
    db: Session, organization: Organization
) -> tuple[Organization, Restaurant]:
    kitchen = hotel_kitchen(db, guest_settings(db, organization.public_id))
    if kitchen is None:
        raise conflict("This hotel has no restaurant here. Send a request instead.")
    return kitchen


@router.get("/stays/{token}/menu", response_model=StayMenu, dependencies=READ)
def open_stay_menu(token: str, db: Session = Depends(get_db)):
    _, organization = _stay(db, token)
    kitchen, restaurant = _stay_kitchen(db, organization)
    tables = (
        db.query(RestaurantTable)
        .filter(RestaurantTable.organization_id == kitchen.public_id)
        .order_by(RestaurantTable.id)
    )
    return StayMenu(
        tables=[StayPlace.model_validate(table) for table in tables],
        **guest_menu(db, kitchen, restaurant).model_dump(),
    )


@router.post(
    "/stays/{token}/orders",
    response_model=GuestOrderResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=WRITE,
)
def order_during_stay(token: str, data: StayOrderInput, db: Session = Depends(get_db)):
    """Goes on the room bill, wherever the guest eats."""
    _, organization = _stay(db, token)
    kitchen, restaurant = _stay_kitchen(db, organization)
    booking, organization = _stay(db, token, lock=True)
    if booking.status != "checked_in":
        raise conflict("You can order after you check in.")
    place, table = f"Room {booking.room.number}", None
    if data.table_id is not None:
        table = find_record(
            db, RestaurantTable, kitchen.public_id, data.table_id, "Table"
        )
        place = f"{table.name} (room {booking.room.number})"
    if kitchen.public_id != organization.public_id:
        place = f"{place}, {organization.name}"[:120]
    order = place_order(
        db, kitchen, restaurant, data, place=place, table=table, booking=booking
    )
    return guest_order(db, order, kitchen)


@router.post(
    "/stays/{token}/requests",
    response_model=StayPage,
    status_code=status.HTTP_201_CREATED,
    dependencies=WRITE,
)
def ask_during_stay(token: str, data: StayRequestInput, db: Session = Depends(get_db)):
    booking, organization = _stay(db, token, lock=True)
    if booking.status != "checked_in":
        raise conflict("You can ask for things after you check in.")
    waiting = (
        db.query(HotelOrder)
        .filter(
            HotelOrder.booking_id == booking.id,
            HotelOrder.status.in_(["new", "in_progress"]),
        )
        .count()
    )
    if waiting >= MAX_OPEN_REQUESTS:
        raise conflict("The hotel is still busy with your other requests.")
    order = HotelOrder(
        organization_id=organization.public_id,
        booking_id=booking.id,
        category=data.category,
        details=data.details,
    )
    db.add(order)
    db.commit()
    ActivityLogService.log(
        db, organization.id, None, "order_created", "order", order.id,
        f"New {order.category} order from the guest in room {booking.room.number}",
    )
    return _stay_page(db, booking, organization)


# --- Booking a room ---------------------------------------------------------


def _hotel(db: Session, token: str) -> tuple[Organization, HotelGuestSettings]:
    settings = (
        db.query(HotelGuestSettings).filter(HotelGuestSettings.token == token).first()
    )
    if settings is None:
        raise _not_found()
    return _organization(db, settings.organization_id, "hotel"), settings


def _check_dates(check_in: date, check_out: date) -> None:
    today = date.today()
    problem = None
    if check_out <= check_in:
        problem = "You must leave after the day you arrive."
    elif check_in < today:
        problem = "That day has passed."
    elif (check_out - check_in).days > MAX_NIGHTS:
        problem = f"You can book at most {MAX_NIGHTS} nights here."
    elif check_in > today + timedelta(days=MAX_DAYS_AHEAD):
        problem = "You can book at most one year ahead."
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)


def _free_rooms(db: Session, organization: Organization, check_in, check_out):
    taken = clashes(db, check_in, check_out).with_entities(HotelBooking.room_id)
    return db.query(HotelRoom).filter(
        HotelRoom.organization_id == organization.public_id,
        HotelRoom.id.notin_(taken),
    )


@router.get("/hotels/{token}", response_model=HotelPage, dependencies=READ)
def open_hotel(
    token: str,
    check_in: date | None = None,
    check_out: date | None = None,
    db: Session = Depends(get_db),
):
    organization, settings = _hotel(db, token)
    room_types = []
    if settings.online_booking and check_in and check_out:
        _check_dates(check_in, check_out)
        free = _free_rooms(db, organization, check_in, check_out)
        room_types = (
            db.query(HotelRoomType)
            .filter(HotelRoomType.id.in_(free.with_entities(HotelRoom.room_type_id)))
            .order_by(HotelRoomType.nightly_price, HotelRoomType.name)
            .all()
        )
    return HotelPage(
        hotel_name=organization.name,
        description=organization.description,
        currency=organization.currency,
        online_booking=settings.online_booking,
        room_types=room_types,
    )


@router.post(
    "/hotels/{token}/bookings",
    response_model=StayLink,
    status_code=status.HTTP_201_CREATED,
    dependencies=BOOK,
)
def book_online(token: str, data: OnlineBookingInput, db: Session = Depends(get_db)):
    organization, settings = _hotel(db, token)
    if not settings.online_booking:
        raise conflict("This hotel does not take bookings here.")
    _check_dates(data.check_in, data.check_out)
    lock_organization(db, organization.public_id)

    def digits(phone: str) -> str:
        # The last nine are the same with and without the country code.
        return re.sub(r"\D", "", phone)[-9:]

    waiting = [
        phone
        for (phone,) in db.query(HotelBooking.guest_phone).filter(
            HotelBooking.organization_id == organization.public_id,
            HotelBooking.booked_online.is_(True),
            HotelBooking.status == "booked",
            HotelBooking.check_out >= date.today(),
        )
        if phone and digits(phone) == digits(data.guest_phone)
    ]
    if len(waiting) >= MAX_BOOKINGS_PER_PHONE:
        raise conflict("There are several bookings with this phone number already.")

    room_type = find_record(
        db, HotelRoomType, organization.public_id, data.room_type_id, "Room type"
    )
    if data.guests > room_type.capacity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This room is for at most {room_type.capacity} guests.",
        )
    room = (
        _free_rooms(db, organization, data.check_in, data.check_out)
        .filter(HotelRoom.room_type_id == room_type.id)
        # A room that is ready first, so that the guest can check in at once.
        .order_by(HotelRoom.housekeeping_status != "ready", HotelRoom.number)
        .first()
    )
    if room is None:
        raise conflict("Sorry, the last room of this kind was just booked.")
    booking = HotelBooking(
        organization_id=organization.public_id,
        room_id=room.id,
        nightly_price=room_type.nightly_price,
        booked_online=True,
        **data.model_dump(exclude={"room_type_id"}),
    )
    db.add(booking)
    db.commit()
    ActivityLogService.log(
        db, organization.id, None, "booking_created", "booking", booking.id,
        f"A guest booked room {room.number} online from {data.check_in} "
        f"to {data.check_out}",
    )
    return StayLink(token=booking.guest_token)
