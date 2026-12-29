"""Rules for the restaurant, shared by the staff pages and the guest pages."""
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.organization_access import lock_organization
from app.models.hotel import HotelBooking, HotelGuestSettings
from app.models.organization import Organization
from app.models.restaurant import (
    MenuItem,
    Restaurant,
    RestaurantOrder,
    RestaurantOrderLine,
    RestaurantTable,
)
from app.schemas.restaurant import (
    GuestMenu,
    GuestMenuItem,
    GuestMenuSection,
    GuestOrderInput,
    GuestOrderResponse,
    OrderLineResponse,
)
from app.services.activity_log_service import ActivityLogService

OPEN_ORDERS = ("new", "cooking", "ready")
# A code can be photographed and misused, so one place cannot fill the kitchen.
MAX_OPEN_ORDERS_PER_PLACE = 30


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def own_restaurant(db: Session, organization: Organization) -> Restaurant:
    """The restaurant of this organization. Made the first time it is needed."""

    def find():
        return (
            db.query(Restaurant)
            .filter(Restaurant.organization_id == organization.public_id)
            .first()
        )

    restaurant = find()
    if restaurant is None:
        lock_organization(db, organization.public_id)
        restaurant = find()
        if restaurant is None:
            restaurant = Restaurant(organization_id=organization.public_id)
            db.add(restaurant)
        db.commit()
    return restaurant


def active_restaurant(db: Session, organization: Organization) -> Restaurant | None:
    """Every restaurant organization has one. A hotel only if it is switched on."""
    if organization.organization_type == "restaurant":
        return own_restaurant(db, organization)
    if organization.organization_type == "hotel":
        return (
            db.query(Restaurant)
            .join(
                HotelGuestSettings, HotelGuestSettings.restaurant_id == Restaurant.id
            )
            .filter(
                Restaurant.organization_id == organization.public_id,
                HotelGuestSettings.organization_id == organization.public_id,
            )
            .first()
        )
    return None


def hotel_kitchen(
    db: Session, settings: HotelGuestSettings
) -> tuple[Organization, Restaurant] | None:
    """The restaurant that cooks for this hotel's rooms, if it still exists."""
    if settings.restaurant is None:
        return None
    organization = settings.restaurant.organization
    if organization.deleted_at is not None:
        return None
    restaurant = active_restaurant(db, organization)
    if restaurant is None or restaurant.id != settings.restaurant_id:
        return None
    return organization, restaurant


def guest_menu(
    db: Session, organization: Organization, restaurant: Restaurant
) -> GuestMenu:
    """Headings and dishes in the order in which they were added."""
    sections: dict[str, list[GuestMenuItem]] = {}
    for item in (
        db.query(MenuItem)
        .filter(MenuItem.organization_id == organization.public_id)
        .order_by(MenuItem.id)
    ):
        sections.setdefault(item.section, []).append(GuestMenuItem.model_validate(item))
    return GuestMenu(
        restaurant_name=organization.name,
        is_open=restaurant.is_open,
        currency=organization.currency,
        payment_note=restaurant.payment_note,
        sections=[
            GuestMenuSection(name=name, items=items) for name, items in sections.items()
        ],
    )


def guest_order(
    db: Session,
    order: RestaurantOrder,
    organization: Organization,
) -> GuestOrderResponse:
    restaurant = active_restaurant(db, organization)
    return GuestOrderResponse(
        token=order.token,
        number=order.number,
        restaurant_name=organization.name,
        place=order.place,
        status=order.status,
        note=order.note,
        total=order.total,
        currency=organization.currency,
        on_room_bill=order.on_room_bill,
        is_paid=order.is_paid,
        payment_note=restaurant.payment_note if restaurant else None,
        created_at=order.created_at,
        lines=[OrderLineResponse.model_validate(line) for line in order.lines],
    )


def place_order(
    db: Session,
    organization: Organization,
    restaurant: Restaurant,
    data: GuestOrderInput,
    *,
    place: str,
    table: RestaurantTable | None = None,
    booking: HotelBooking | None = None,
) -> RestaurantOrder:
    """Send a guest's order to the kitchen."""
    # Orders of one restaurant wait for each other, so numbers never clash.
    lock_organization(db, organization.public_id)
    db.refresh(restaurant)
    orders = db.query(RestaurantOrder).filter(
        RestaurantOrder.organization_id == organization.public_id
    )
    same_place = orders.filter(
        RestaurantOrder.booking_id == booking.id
        if booking is not None
        else RestaurantOrder.table_id == table.id
    )
    # The phone may send again after a bad connection. That is the same order.
    earlier = orders.filter(RestaurantOrder.request_key == data.request_key).first()
    if earlier is not None:
        if same_place.filter(RestaurantOrder.id == earlier.id).first() is None:
            raise conflict("This order was already sent.")
        return earlier

    if not restaurant.is_open:
        raise conflict("The kitchen is closed now, so you cannot order.")
    waiting = same_place.filter(RestaurantOrder.status.in_(OPEN_ORDERS)).count()
    if waiting >= MAX_OPEN_ORDERS_PER_PLACE:
        raise conflict("Many orders are waiting here already. Please wait a little.")

    items = {
        item.public_id: item
        for item in db.query(MenuItem).filter(
            MenuItem.organization_id == organization.public_id,
            MenuItem.public_id.in_([line.item_id for line in data.lines]),
        )
    }
    lines: list[RestaurantOrderLine] = []
    for line in data.lines:
        item = items.get(line.item_id)
        if item is None:
            raise conflict("The menu has changed. Look at your order again.")
        if not item.is_available:
            raise conflict(f"{item.name} is sold out. Take it out of your order.")
        lines.append(
            RestaurantOrderLine(
                name=item.name, price=item.price, quantity=line.quantity
            )
        )
    total = sum((line.price * line.quantity for line in lines), Decimal(0))
    if total != data.expected_total:
        raise conflict("A price has changed. Look at your order again.")

    last = orders.order_by(RestaurantOrder.number.desc()).first()
    order = RestaurantOrder(
        organization_id=organization.public_id,
        number=last.number + 1 if last else 1,
        request_key=data.request_key,
        table_id=table.id if table is not None else None,
        booking_id=booking.id if booking is not None else None,
        on_room_bill=booking is not None,
        place=place,
        guest_name=data.guest_name or None,
        note=data.note or None,
        total=total,
        lines=lines,
    )
    db.add(order)
    db.commit()
    ActivityLogService.log(
        db, organization.id, None, "restaurant_order_created", "restaurant_order",
        order.id, f"A guest sent order {order.number} for {place}",
    )
    return order


def connected_hotels(db: Session, restaurant: Restaurant) -> list[Organization]:
    """Other organizations whose rooms order from this kitchen."""
    return (
        db.query(Organization)
        .join(
            HotelGuestSettings,
            HotelGuestSettings.organization_id == Organization.public_id,
        )
        .filter(
            HotelGuestSettings.restaurant_id == restaurant.id,
            Organization.public_id != restaurant.organization_id,
            Organization.deleted_at.is_(None),
        )
        .order_by(Organization.name)
        .all()
    )


def change_currency(db: Session, organization: Organization, currency: str) -> None:
    """Old prices would be wrong in a new currency, so only before the start."""
    if currency == organization.currency:
        return
    organization_id: UUID = organization.public_id
    if (
        db.query(RestaurantOrder.id)
        .filter(RestaurantOrder.organization_id == organization_id)
        .first()
        or db.query(HotelBooking.id)
        .filter(
            HotelBooking.organization_id == organization_id,
            HotelBooking.nightly_price > 0,
        )
        .first()
    ):
        raise conflict("There are orders or bookings in the old currency already.")
    settings = (
        db.query(HotelGuestSettings)
        .filter(HotelGuestSettings.organization_id == organization_id)
        .first()
    )
    kitchen = hotel_kitchen(db, settings) if settings else None
    restaurant = active_restaurant(db, organization)
    if (kitchen and kitchen[0].public_id != organization_id) or (
        restaurant and connected_hotels(db, restaurant)
    ):
        raise conflict(
            "The hotel and the restaurant are connected, so they need the same "
            "currency. Disconnect them first."
        )
    organization.currency = currency
