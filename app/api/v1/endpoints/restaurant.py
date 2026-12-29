"""The restaurant's own pages: menu, tables, kitchen and records.

Everybody who works here (employee and higher, and members of the kitchen
department) can move orders. Managers and the head of the kitchen also change
the menu and the tables. Guests use app/api/v1/endpoints/guest.py.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_current_user
from app.core.guest_links import new_guest_token
from app.core.organization_access import (
    find_record,
    has_role,
    lock_organization,
    require_organization,
)
from app.core.roles import Roles
from app.core.unit_access import forbidden, leads_function
from app.database.session import get_db
from app.models.hotel import HotelGuestSettings
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.restaurant import (
    MenuItem,
    Restaurant,
    RestaurantOrder,
    RestaurantOrderLine,
    RestaurantTable,
)
from app.models.user import User
from app.schemas.restaurant import (
    ConnectedHotel,
    MenuItemAvailable,
    MenuItemInput,
    MenuItemResponse,
    RestaurantOrderPaid,
    RestaurantOrderResponse,
    RestaurantOrderStatusUpdate,
    RestaurantReport,
    RestaurantSettings,
    RestaurantSettingsInput,
    TableInput,
    TableResponse,
    TablesInput,
)
from app.services.activity_log_service import ActivityLogService
from app.services.restaurant_service import (
    OPEN_ORDERS,
    active_restaurant,
    change_currency,
    conflict,
    connected_hotels,
)
from app.services.status_flow import require_step

router = APIRouter(
    prefix="/organizations/{organization_id}/restaurant", tags=["Restaurant"]
)

MAX_DAYS = 100
# One step back is allowed, because people press the wrong button.
ORDER_FLOW = {
    "new": {"cooking", "cancelled"},
    "cooking": {"ready", "new", "cancelled"},
    "ready": {"served", "cooking", "cancelled"},
    "served": set(),
    "cancelled": set(),
}


class Access:
    """One person in one restaurant."""

    def __init__(
        self,
        db: Session,
        organization: Organization,
        membership: Membership,
        restaurant: Restaurant,
        user: User,
    ):
        self.organization = organization
        self.membership = membership
        self.restaurant = restaurant
        self.can_manage = has_role(membership, Roles.MANAGER) or any(
            leads_function(db, organization.public_id, user.public_id, name)
            for name in ("kitchen", "food_beverage")
        )
        self.can_cook = (
            self.can_manage
            or has_role(membership, Roles.EMPLOYEE)
            or db.query(OrganizationUnitMembership.id)
            .join(
                OrganizationUnit,
                OrganizationUnit.id == OrganizationUnitMembership.organization_unit_id,
            )
            .filter(
                OrganizationUnit.organization_id == organization.public_id,
                OrganizationUnit.function == "kitchen",
                OrganizationUnit.deleted_at.is_(None),
                OrganizationUnitMembership.user_id == user.public_id,
            )
            .first()
            is not None
        )


def _access(db: Session, organization_id: UUID, user: User) -> Access:
    organization, membership = require_organization(
        db, organization_id, user, Roles.VIEWER
    )
    restaurant = active_restaurant(db, organization)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found."
        )
    return Access(db, organization, membership, restaurant, user)


def _manager(db: Session, organization_id: UUID, user: User) -> Access:
    access = _access(db, organization_id, user)
    if not access.can_manage:
        raise forbidden()
    return access


def _cook(db: Session, organization_id: UUID, user: User) -> Access:
    access = _access(db, organization_id, user)
    if not access.can_cook:
        raise forbidden()
    return access


def _save(db: Session, duplicate_message: str) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise conflict(duplicate_message) from error


def _log(db, access, user, action, kind, record_id, description) -> None:
    ActivityLogService.log(
        db, access.organization.id, user.id, action, kind, record_id, description
    )


# --- Settings ---------------------------------------------------------------


def _settings(db: Session, access: Access) -> RestaurantSettings:
    return RestaurantSettings(
        is_open=access.restaurant.is_open,
        currency=access.organization.currency,
        payment_note=access.restaurant.payment_note,
        connected_hotels=[
            ConnectedHotel(organization_id=hotel.public_id, name=hotel.name)
            for hotel in connected_hotels(db, access.restaurant)
        ],
        can_manage=access.can_manage,
        can_cook=access.can_cook,
        can_disconnect=has_role(access.membership, Roles.ADMIN),
    )


@router.get("", response_model=RestaurantSettings)
def get_settings(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _settings(db, _access(db, organization_id, current_user))


@router.put("", response_model=RestaurantSettings)
def update_settings(
    organization_id: UUID,
    data: RestaurantSettingsInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    lock_organization(db, organization_id)
    change_currency(db, access.organization, data.currency)
    access.restaurant.is_open = data.is_open
    access.restaurant.payment_note = data.payment_note or None
    db.commit()
    _log(db, access, current_user, "restaurant_updated", "restaurant",
         access.restaurant.id,
         f"Restaurant is {'open' if data.is_open else 'closed'} for orders")
    return _settings(db, access)


@router.delete("/hotels/{hotel_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_hotel(
    organization_id: UUID,
    hotel_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Stop cooking for another organization's rooms."""
    access = _access(db, organization_id, current_user)
    if not has_role(access.membership, Roles.ADMIN) or hotel_id == organization_id:
        raise forbidden()
    settings = (
        db.query(HotelGuestSettings)
        .filter(
            HotelGuestSettings.organization_id == hotel_id,
            HotelGuestSettings.restaurant_id == access.restaurant.id,
        )
        .first()
    )
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found."
        )
    settings.restaurant_id = None
    db.commit()
    _log(db, access, current_user, "hotel_disconnected", "restaurant",
         access.restaurant.id, "Stopped taking orders from a hotel")


# --- Menu -------------------------------------------------------------------

SAME_DISH = "This dish is already on the menu under the same heading."


@router.get("/menu", response_model=list[MenuItemResponse])
def list_menu(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _access(db, organization_id, current_user)
    return (
        db.query(MenuItem)
        .filter(MenuItem.organization_id == organization_id)
        .order_by(MenuItem.id)
        .all()
    )


@router.post(
    "/menu", response_model=MenuItemResponse, status_code=status.HTTP_201_CREATED
)
def create_menu_item(
    organization_id: UUID,
    data: MenuItemInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    item = MenuItem(organization_id=organization_id, **data.model_dump())
    db.add(item)
    _save(db, SAME_DISH)
    _log(db, access, current_user, "menu_item_created", "menu_item", item.id,
         f"Added '{item.name}' to the menu")
    return item


@router.put("/menu/{item_id}", response_model=MenuItemResponse)
def update_menu_item(
    organization_id: UUID,
    item_id: UUID,
    data: MenuItemInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    item = find_record(db, MenuItem, organization_id, item_id, "Dish")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    _save(db, SAME_DISH)
    _log(db, access, current_user, "menu_item_updated", "menu_item", item.id,
         f"Changed '{item.name}' on the menu")
    return item


@router.patch("/menu/{item_id}/available", response_model=MenuItemResponse)
def set_menu_item_available(
    organization_id: UUID,
    item_id: UUID,
    data: MenuItemAvailable,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The kitchen knows first when something is sold out."""
    access = _cook(db, organization_id, current_user)
    item = find_record(db, MenuItem, organization_id, item_id, "Dish")
    item.is_available = data.is_available
    db.commit()
    _log(db, access, current_user, "menu_item_updated", "menu_item", item.id,
         f"'{item.name}' is {'available' if data.is_available else 'sold out'}")
    return item


@router.delete("/menu/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_menu_item(
    organization_id: UUID,
    item_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Earlier orders keep their own copy of the name and price."""
    access = _manager(db, organization_id, current_user)
    item = find_record(db, MenuItem, organization_id, item_id, "Dish")
    _log(db, access, current_user, "menu_item_deleted", "menu_item", item.id,
         f"Removed '{item.name}' from the menu")
    db.delete(item)
    db.commit()


# --- Tables -----------------------------------------------------------------

SAME_TABLE = "There is already a table with this name."


@router.get("/tables", response_model=list[TableResponse])
def list_tables(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """With the secret codes, so not for viewers."""
    _cook(db, organization_id, current_user)
    return (
        db.query(RestaurantTable)
        .filter(RestaurantTable.organization_id == organization_id)
        .order_by(RestaurantTable.id)
        .all()
    )


@router.post(
    "/tables", response_model=list[TableResponse], status_code=status.HTTP_201_CREATED
)
def create_tables(
    organization_id: UUID,
    data: TablesInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    tables = [
        RestaurantTable(organization_id=organization_id, name=name)
        for name in data.names
    ]
    db.add_all(tables)
    _save(db, SAME_TABLE)
    _log(db, access, current_user, "restaurant_tables_created", "restaurant_table",
         tables[0].id, f"Added {len(tables)} table(s) with a QR code")
    return tables


@router.put("/tables/{table_id}", response_model=TableResponse)
def rename_table(
    organization_id: UUID,
    table_id: UUID,
    data: TableInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    table = find_record(db, RestaurantTable, organization_id, table_id, "Table")
    table.name = data.name
    _save(db, SAME_TABLE)
    _log(db, access, current_user, "restaurant_table_updated", "restaurant_table",
         table.id, f"Renamed a table to '{table.name}'")
    return table


@router.post("/tables/{table_id}/new-code", response_model=TableResponse)
def new_table_code(
    organization_id: UUID,
    table_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Stops the old QR code, for example when somebody misuses it."""
    access = _manager(db, organization_id, current_user)
    table = find_record(db, RestaurantTable, organization_id, table_id, "Table")
    table.token = new_guest_token()
    db.commit()
    _log(db, access, current_user, "restaurant_table_updated", "restaurant_table",
         table.id, f"Made a new QR code for '{table.name}'")
    return table


@router.delete("/tables/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_table(
    organization_id: UUID,
    table_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _manager(db, organization_id, current_user)
    table = find_record(db, RestaurantTable, organization_id, table_id, "Table")
    _log(db, access, current_user, "restaurant_table_deleted", "restaurant_table",
         table.id, f"Removed table '{table.name}'")
    db.delete(table)
    db.commit()


# --- Orders -----------------------------------------------------------------


def _between(start: date, end: date):
    """From the start of the first day to the end of the last, server time."""
    return (
        RestaurantOrder.created_at >= datetime.combine(start, time.min).astimezone(),
        RestaurantOrder.created_at
        < datetime.combine(end + timedelta(days=1), time.min).astimezone(),
    )


@router.get("/orders", response_model=list[RestaurantOrderResponse])
def list_orders(
    organization_id: UUID,
    view: Literal["open", "unpaid", "day"] = "open",
    day: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ "open" is the kitchen screen, with the order that waits longest first."""
    _access(db, organization_id, current_user)
    orders = (
        db.query(RestaurantOrder)
        .options(selectinload(RestaurantOrder.lines))
        .filter(RestaurantOrder.organization_id == organization_id)
    )
    if view == "open":
        return (
            orders.filter(RestaurantOrder.status.in_(OPEN_ORDERS))
            .order_by(RestaurantOrder.id)
            .limit(300)
            .all()
        )
    if view == "unpaid":
        orders = orders.filter(
            RestaurantOrder.paid_at.is_(None),
            RestaurantOrder.on_room_bill.is_(False),
            RestaurantOrder.status != "cancelled",
        )
    else:
        chosen = day or date.today()
        orders = orders.filter(*_between(chosen, chosen))
    return orders.order_by(RestaurantOrder.id.desc()).limit(500).all()


def _locked_order(db: Session, organization_id: UUID, order_id: UUID) -> RestaurantOrder:
    lock_organization(db, organization_id)
    return find_record(db, RestaurantOrder, organization_id, order_id, "Order")


@router.patch("/orders/{order_id}", response_model=RestaurantOrderResponse)
def move_order(
    organization_id: UUID,
    order_id: UUID,
    data: RestaurantOrderStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _cook(db, organization_id, current_user)
    order = _locked_order(db, organization_id, order_id)
    require_step(ORDER_FLOW, order.status, data.status)
    if data.status == "cancelled" and order.is_paid:
        raise conflict("This order is paid. Give the money back first.")
    order.status = data.status
    db.commit()
    _log(db, access, current_user, "restaurant_order_updated", "restaurant_order",
         order.id, f"Order {order.number}: {data.status}")
    return order


@router.put("/orders/{order_id}/paid", response_model=RestaurantOrderResponse)
def set_order_paid(
    organization_id: UUID,
    order_id: UUID,
    data: RestaurantOrderPaid,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _cook(db, organization_id, current_user)
    order = _locked_order(db, organization_id, order_id)
    if order.on_room_bill:
        raise conflict("This order is on the room bill. The hotel takes the money.")
    if order.status == "cancelled":
        raise conflict("This order was cancelled.")
    if data.paid != order.is_paid:
        order.paid_at = datetime.now().astimezone() if data.paid else None
        db.commit()
        _log(db, access, current_user, "restaurant_order_paid", "restaurant_order",
             order.id,
             f"Order {order.number}: {'paid' if data.paid else 'not paid'}")
    return order


@router.get("/report", response_model=RestaurantReport)
def report(
    organization_id: UUID,
    start: date,
    end: date,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _manager(db, organization_id, current_user)
    if end < start or (end - start).days >= MAX_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Choose between 1 and {MAX_DAYS} days.",
        )
    wanted = (RestaurantOrder.organization_id == organization_id, *_between(start, end))
    counts = {"orders": 0, "cancelled": 0}
    sums = {"paid": Decimal(0), "on_room_bills": Decimal(0), "unpaid": Decimal(0)}
    paid = RestaurantOrder.paid_at.isnot(None)
    for order_status, on_room_bill, is_paid, count, total in (
        db.query(
            RestaurantOrder.status,
            RestaurantOrder.on_room_bill,
            paid,
            func.count(),
            func.sum(RestaurantOrder.total),
        )
        .filter(*wanted)
        .group_by(RestaurantOrder.status, RestaurantOrder.on_room_bill, paid)
    ):
        if order_status == "cancelled":
            counts["cancelled"] += count
            continue
        counts["orders"] += count
        kind = "on_room_bills" if on_room_bill else "paid" if is_paid else "unpaid"
        sums[kind] += total
    quantity = func.sum(RestaurantOrderLine.quantity)
    items = (
        db.query(
            RestaurantOrderLine.name,
            quantity,
            func.sum(RestaurantOrderLine.quantity * RestaurantOrderLine.price),
        )
        .join(RestaurantOrder, RestaurantOrder.id == RestaurantOrderLine.order_id)
        .filter(*wanted, RestaurantOrder.status != "cancelled")
        .group_by(RestaurantOrderLine.name)
        .order_by(quantity.desc(), RestaurantOrderLine.name)
        .limit(100)
    )
    return {
        "start": start,
        "end": end,
        **counts,
        **sums,
        "total": sum(sums.values()),
        "items": [
            {"name": name, "quantity": count, "total": total}
            for name, count, total in items
        ],
    }
