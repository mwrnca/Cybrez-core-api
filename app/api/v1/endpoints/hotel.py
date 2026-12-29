"""Hotel module. Only for organizations of type "hotel".

Managers set up rooms. Employees work with bookings, housekeeping and orders.
Viewers can look, but do not see guests' phone numbers and notes.
"""
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.organization_access import (
    find_record,
    has_role,
    lock_organization,
    require_organization,
)
from app.core.roles import Roles
from app.database.session import get_db
from app.models.hotel import HotelBooking, HotelOrder, HotelRoom, HotelRoomType
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.schemas.hotel import (
    AmountPaid,
    BookingInput,
    BookingResponse,
    GuestLink,
    HotelGuestSettingsInput,
    HotelGuestSettingsResponse,
    HotelRestaurant,
    HotelRestaurantInput,
    HousekeepingUpdate,
    OrderInput,
    OrderResponse,
    OrderStatusUpdate,
    RestaurantChoice,
    RoomInput,
    RoomResponse,
    RoomTypeInput,
    RoomTypeResponse,
)
from app.services.activity_log_service import ActivityLogService
from app.services.hotel_service import (
    bill,
    cancel_stay,
    end_stay,
    ensure_free,
    food_totals,
    guest_link,
    guest_settings,
    start_stay,
)
from app.services.restaurant_service import (
    change_currency,
    conflict,
    hotel_kitchen,
    own_restaurant,
)
from app.services.status_flow import require_step

router = APIRouter(prefix="/organizations/{organization_id}/hotel", tags=["Hotel"])

MAX_DAYS = 100
HOUSEKEEPING_FLOW = {
    "clean": {"inspect"},
    "inspect": {"ready", "clean"},
    "ready": {"clean"},
}
ORDER_FLOW = {
    "new": {"in_progress", "cancelled"},
    "in_progress": {"delivered", "cancelled"},
    "delivered": set(),
    "cancelled": set(),
}


def _hotel(
    db: Session, organization_id: UUID, user: User, minimum_role: str = Roles.VIEWER
) -> tuple[Organization, Membership]:
    return require_organization(db, organization_id, user, minimum_role, "hotel")


def _save(db: Session, duplicate_message: str) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise conflict(duplicate_message) from error


def _log(db, organization, user, action, record, kind, description) -> None:
    ActivityLogService.log(
        db, organization.id, user.id, action, kind, record.id, description
    )


# --- Room types and rooms ---------------------------------------------------


@router.get("/room-types", response_model=list[RoomTypeResponse])
def list_room_types(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _hotel(db, organization_id, current_user)
    return (
        db.query(HotelRoomType)
        .filter(HotelRoomType.organization_id == organization_id)
        .order_by(HotelRoomType.name)
        .all()
    )


@router.post(
    "/room-types", response_model=RoomTypeResponse, status_code=status.HTTP_201_CREATED
)
def create_room_type(
    organization_id: UUID,
    data: RoomTypeInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    room_type = HotelRoomType(organization_id=organization_id, **data.model_dump())
    db.add(room_type)
    _save(db, "There is already a room type with this name.")
    _log(db, organization, current_user, "room_type_created", room_type, "room_type",
         f"Added room type '{room_type.name}'")
    return room_type


@router.put("/room-types/{room_type_id}", response_model=RoomTypeResponse)
def update_room_type(
    organization_id: UUID,
    room_type_id: UUID,
    data: RoomTypeInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    room_type = find_record(db, HotelRoomType, organization_id, room_type_id, "Room type")
    for key, value in data.model_dump().items():
        setattr(room_type, key, value)
    _save(db, "There is already a room type with this name.")
    _log(db, organization, current_user, "room_type_updated", room_type, "room_type",
         f"Changed room type '{room_type.name}'")
    return room_type


@router.delete("/room-types/{room_type_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room_type(
    organization_id: UUID,
    room_type_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    lock_organization(db, organization_id)
    room_type = find_record(db, HotelRoomType, organization_id, room_type_id, "Room type")
    if db.query(HotelRoom.id).filter(HotelRoom.room_type_id == room_type.id).first():
        raise conflict("Some rooms still use this type. Change those rooms first.")
    ActivityLogService.log(
        db, organization.id, current_user.id, "room_type_deleted", "room_type",
        room_type.id, f"Deleted room type '{room_type.name}'",
    )
    db.delete(room_type)
    db.commit()


def _room_responses(db: Session, rooms: list[HotelRoom]) -> list[RoomResponse]:
    occupied = {
        room_id
        for (room_id,) in db.query(HotelBooking.room_id).filter(
            HotelBooking.room_id.in_([room.id for room in rooms]),
            HotelBooking.status == "checked_in",
        )
    }
    responses = []
    for room in rooms:
        response = RoomResponse.model_validate(room)
        response.occupied = room.id in occupied
        responses.append(response)
    return responses


@router.get("/rooms", response_model=list[RoomResponse])
def list_rooms(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _hotel(db, organization_id, current_user)
    rooms = (
        db.query(HotelRoom)
        .options(joinedload(HotelRoom.room_type))
        .filter(HotelRoom.organization_id == organization_id)
        .order_by(HotelRoom.number)
        .all()
    )
    return _room_responses(db, rooms)


@router.post("/rooms", response_model=RoomResponse, status_code=status.HTTP_201_CREATED)
def create_room(
    organization_id: UUID,
    data: RoomInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    lock_organization(db, organization_id)
    room_type = find_record(
        db, HotelRoomType, organization_id, data.room_type_id, "Room type"
    )
    room = HotelRoom(
        organization_id=organization_id, number=data.number, room_type_id=room_type.id
    )
    db.add(room)
    _save(db, "There is already a room with this number.")
    _log(db, organization, current_user, "room_created", room, "room",
         f"Added room {room.number}")
    return _room_responses(db, [room])[0]


@router.put("/rooms/{room_id}", response_model=RoomResponse)
def update_room(
    organization_id: UUID,
    room_id: UUID,
    data: RoomInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    lock_organization(db, organization_id)
    room = find_record(db, HotelRoom, organization_id, room_id, "Room")
    room_type = find_record(
        db, HotelRoomType, organization_id, data.room_type_id, "Room type"
    )
    room.number = data.number
    room.room_type_id = room_type.id
    _save(db, "There is already a room with this number.")
    _log(db, organization, current_user, "room_updated", room, "room",
         f"Changed room {room.number}")
    return _room_responses(db, [room])[0]


@router.delete("/rooms/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    organization_id: UUID,
    room_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    lock_organization(db, organization_id)
    room = find_record(db, HotelRoom, organization_id, room_id, "Room")
    if db.query(HotelBooking.id).filter(HotelBooking.room_id == room.id).first():
        raise conflict("This room has bookings, so it cannot be deleted.")
    ActivityLogService.log(
        db, organization.id, current_user.id, "room_deleted", "room", room.id,
        f"Deleted room {room.number}",
    )
    db.delete(room)
    db.commit()


@router.patch("/rooms/{room_id}/housekeeping", response_model=RoomResponse)
def update_housekeeping(
    organization_id: UUID,
    room_id: UUID,
    data: HousekeepingUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    lock_organization(db, organization_id)
    room = find_record(db, HotelRoom, organization_id, room_id, "Room")
    require_step(HOUSEKEEPING_FLOW, room.housekeeping_status, data.status)
    room.housekeeping_status = data.status
    room.housekeeping_note = data.note or None
    db.commit()
    _log(db, organization, current_user, "housekeeping_updated", room, "room",
         f"Room {room.number} housekeeping: {data.status}")
    return _room_responses(db, [room])[0]


# --- Bookings ---------------------------------------------------------------


def _booking_responses(
    db: Session, bookings: list[HotelBooking], membership: Membership
) -> list[BookingResponse]:
    food = food_totals(db, [booking.id for booking in bookings])
    responses = []
    for booking in bookings:
        booking.bill = bill(booking, food.get(booking.id, Decimal(0)))
        response = BookingResponse.model_validate(booking)
        if not has_role(membership, Roles.EMPLOYEE):
            response.guest_phone = None
            response.notes = None
        responses.append(response)
    return responses


def _booking_response(
    db: Session, booking: HotelBooking, membership: Membership
) -> BookingResponse:
    return _booking_responses(db, [booking], membership)[0]


def _require_space(room: HotelRoom, guests: int) -> None:
    if guests > room.room_type.capacity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Room {room.number} is for at most {room.room_type.capacity} guests.",
        )


@router.get("/bookings", response_model=list[BookingResponse])
def list_bookings(
    organization_id: UUID,
    start: date,
    end: date,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Every stay that touches these days, and every guest still in the hotel."""
    _, membership = _hotel(db, organization_id, current_user)
    if end < start or (end - start).days >= MAX_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Choose between 1 and {MAX_DAYS} days.",
        )
    bookings = (
        db.query(HotelBooking)
        .options(joinedload(HotelBooking.room))
        .filter(
            HotelBooking.organization_id == organization_id,
            or_(
                and_(HotelBooking.check_in <= end, HotelBooking.check_out >= start),
                HotelBooking.status == "checked_in",
            ),
        )
        .order_by(HotelBooking.check_in, HotelBooking.id)
    )
    return _booking_responses(db, bookings.all(), membership)


@router.post(
    "/bookings", response_model=BookingResponse, status_code=status.HTTP_201_CREATED
)
def create_booking(
    organization_id: UUID,
    data: BookingInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    lock_organization(db, organization_id)
    room = find_record(db, HotelRoom, organization_id, data.room_id, "Room")
    _require_space(room, data.guests)
    ensure_free(db, room, data.check_in, data.check_out)
    booking = HotelBooking(
        organization_id=organization_id,
        room_id=room.id,
        created_by=current_user.public_id,
        nightly_price=room.room_type.nightly_price,
        **data.model_dump(exclude={"room_id"}),
    )
    db.add(booking)
    db.commit()
    _log(db, organization, current_user, "booking_created", booking, "booking",
         f"Booked room {room.number} from {data.check_in} to {data.check_out}")
    return _booking_response(db, booking, membership)


def _locked_booking(db: Session, organization_id: UUID, booking_id: UUID) -> HotelBooking:
    lock_organization(db, organization_id)
    return find_record(db, HotelBooking, organization_id, booking_id, "Booking")


@router.put("/bookings/{booking_id}", response_model=BookingResponse)
def update_booking(
    organization_id: UUID,
    booking_id: UUID,
    data: BookingInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    if booking.status not in {"booked", "checked_in"}:
        raise conflict("This booking is finished, so it cannot be changed.")
    room = find_record(db, HotelRoom, organization_id, data.room_id, "Room")
    if booking.status == "checked_in" and (
        room.id != booking.room_id or data.check_in != booking.check_in
    ):
        raise conflict("The guest is already in this room. Only the end can change.")
    _require_space(room, data.guests)
    ensure_free(db, room, data.check_in, data.check_out, exclude_id=booking.id)
    for key, value in data.model_dump(exclude={"room_id"}).items():
        setattr(booking, key, value)
    if room.room_type_id != booking.room.room_type_id:
        booking.nightly_price = room.room_type.nightly_price
    booking.room_id = room.id
    db.commit()
    _log(db, organization, current_user, "booking_updated", booking, "booking",
         f"Changed booking for room {room.number}: {data.check_in} to {data.check_out}")
    return _booking_response(db, booking, membership)


@router.post("/bookings/{booking_id}/check-in", response_model=BookingResponse)
def check_in(
    organization_id: UUID,
    booking_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    start_stay(db, organization, booking, current_user.id)
    return _booking_response(db, booking, membership)


@router.post("/bookings/{booking_id}/check-out", response_model=BookingResponse)
def check_out(
    organization_id: UUID,
    booking_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    end_stay(db, organization, booking, current_user.id)
    return _booking_response(db, booking, membership)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking(
    organization_id: UUID,
    booking_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    cancel_stay(db, organization, booking, current_user.id)
    return _booking_response(db, booking, membership)


@router.put("/bookings/{booking_id}/paid", response_model=BookingResponse)
def set_amount_paid(
    organization_id: UUID,
    booking_id: UUID,
    data: AmountPaid,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The total this guest paid so far. CYBREZ does not move any money."""
    organization, membership = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    booking.amount_paid = data.amount_paid
    db.commit()
    _log(db, organization, current_user, "booking_paid", booking, "booking",
         f"Room {booking.room.number}: paid {data.amount_paid} in total")
    return _booking_response(db, booking, membership)


@router.post("/bookings/{booking_id}/guest-link", response_model=GuestLink)
def get_guest_link(
    organization_id: UUID,
    booking_id: UUID,
    new: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The guest's own page. Whoever has this link can use it."""
    organization, _ = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, booking_id)
    token = guest_link(db, booking, new=new)
    if new:
        _log(db, organization, current_user, "guest_link_changed", booking, "booking",
             f"Made a new guest link for room {booking.room.number}")
    return {"token": token}


# --- What guests may do themselves ------------------------------------------


def _guest_settings(db: Session, organization: Organization) -> HotelGuestSettingsResponse:
    settings = guest_settings(db, organization.public_id)
    kitchen = hotel_kitchen(db, settings)
    return HotelGuestSettingsResponse(
        token=settings.token,
        online_booking=settings.online_booking,
        self_check_in=settings.self_check_in,
        arrival_note=settings.arrival_note,
        payment_note=settings.payment_note,
        currency=organization.currency,
        restaurant=kitchen
        and HotelRestaurant(
            organization_id=kitchen[0].public_id,
            name=kitchen[0].name,
            is_own=kitchen[0].public_id == organization.public_id,
        ),
    )


@router.get("/guest-settings", response_model=HotelGuestSettingsResponse)
def get_guest_settings(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user)
    return _guest_settings(db, organization)


@router.put("/guest-settings", response_model=HotelGuestSettingsResponse)
def update_guest_settings(
    organization_id: UUID,
    data: HotelGuestSettingsInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.MANAGER)
    settings = guest_settings(db, organization_id)
    lock_organization(db, organization_id)
    change_currency(db, organization, data.currency)
    settings.online_booking = data.online_booking
    settings.self_check_in = data.self_check_in
    settings.arrival_note = data.arrival_note or None
    settings.payment_note = data.payment_note or None
    db.commit()
    _log(db, organization, current_user, "guest_settings_updated", settings, "hotel",
         "Changed what guests can do themselves")
    return _guest_settings(db, organization)


def _my_restaurants(db: Session, user: User):
    """Restaurants this person runs, as owner or admin."""
    return (
        db.query(Organization)
        .join(Membership, Membership.organization_id == Organization.public_id)
        .filter(
            Membership.user_id == user.public_id,
            Membership.role.in_([Roles.OWNER, Roles.ADMIN]),
            Organization.organization_type == "restaurant",
            Organization.deleted_at.is_(None),
        )
    )


@router.get("/restaurant-choices", response_model=list[RestaurantChoice])
def list_restaurant_choices(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _hotel(db, organization_id, current_user, Roles.ADMIN)
    return [
        RestaurantChoice(organization_id=item.public_id, name=item.name)
        for item in _my_restaurants(db, current_user).order_by(Organization.name)
    ]


@router.put("/restaurant", response_model=HotelGuestSettingsResponse)
def choose_restaurant(
    organization_id: UUID,
    data: HotelRestaurantInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """No restaurant, the hotel's own, or one that this person also runs."""
    organization, _ = _hotel(db, organization_id, current_user, Roles.ADMIN)
    settings = guest_settings(db, organization_id)
    if data.kind == "none":
        settings.restaurant_id = None
        name = "no restaurant"
    elif data.kind == "own":
        settings.restaurant_id = own_restaurant(db, organization).id
        name = "its own restaurant"
    else:
        other = (
            _my_restaurants(db, current_user)
            .filter(Organization.public_id == data.organization_id)
            .first()
        )
        if other is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found."
            )
        if other.currency != organization.currency:
            raise conflict(
                f"The restaurant uses {other.currency} and the hotel uses "
                f"{organization.currency}. Both need the same currency."
            )
        settings.restaurant_id = own_restaurant(db, other).id
        name = other.name
    db.commit()
    _log(db, organization, current_user, "hotel_restaurant_changed", settings, "hotel",
         f"Room service now comes from {name}")
    return _guest_settings(db, organization)


# --- Guest orders -----------------------------------------------------------


@router.get("/orders", response_model=list[OrderResponse])
def list_orders(
    organization_id: UUID,
    open_only: bool = True,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _hotel(db, organization_id, current_user)
    orders = (
        db.query(HotelOrder)
        .options(joinedload(HotelOrder.booking).joinedload(HotelBooking.room))
        .filter(HotelOrder.organization_id == organization_id)
    )
    if open_only:
        orders = orders.filter(HotelOrder.status.in_(["new", "in_progress"]))
    return orders.order_by(HotelOrder.id.desc()).limit(limit).all()


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    organization_id: UUID,
    data: OrderInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    booking = _locked_booking(db, organization_id, data.booking_id)
    if booking.status != "checked_in":
        raise conflict("Only a guest who is checked in can order.")
    order = HotelOrder(
        organization_id=organization_id,
        booking_id=booking.id,
        category=data.category,
        details=data.details,
        created_by=current_user.public_id,
    )
    db.add(order)
    db.commit()
    _log(db, organization, current_user, "order_created", order, "order",
         f"New {order.category} order for room {booking.room.number}")
    return order


@router.patch("/orders/{order_id}", response_model=OrderResponse)
def update_order(
    organization_id: UUID,
    order_id: UUID,
    data: OrderStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _hotel(db, organization_id, current_user, Roles.EMPLOYEE)
    lock_organization(db, organization_id)
    order = find_record(db, HotelOrder, organization_id, order_id, "Order")
    require_step(ORDER_FLOW, order.status, data.status)
    order.status = data.status
    db.commit()
    _log(db, organization, current_user, "order_updated", order, "order",
         f"Order for room {order.room_number}: {data.status.replace('_', ' ')}")
    return order
