"""Logistics module. Only for organizations of type "logistics".

Managers plan and assign. Everyone else sees only their own deliveries, the
same rule as for tasks.
"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from pydantic import AwareDatetime
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.organization_access import (
    find_record,
    has_role,
    lock_organization,
    require_organization,
)
from app.core.roles import Roles
from app.core.unit_access import forbidden, leads_function
from app.database.session import get_db
from app.models.logistics import (
    Delivery,
    DeliveryNote,
    LogisticsDriver,
    LogisticsVehicle,
)
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.schemas.logistics import (
    DeliveryAssign,
    DeliveryInput,
    DeliveryNoteInput,
    DeliveryNoteResponse,
    DeliveryResponse,
    DeliveryStatus,
    DeliveryStatusUpdate,
    DriverInput,
    DriverResponse,
    VehicleInput,
    VehicleResponse,
)
from app.services import upload_service
from app.services.activity_log_service import ActivityLogService
from app.services.notification_service import NotificationService
from app.services.status_flow import require_step

router = APIRouter(
    prefix="/organizations/{organization_id}/logistics", tags=["Logistics"]
)

MAX_PHOTO_BYTES = 10 * 1024 * 1024
ON_THE_ROAD = ("picked_up", "in_transit")
ACTIVE = ("assigned", *ON_THE_ROAD)
FLOW = {
    "pending": {"assigned"},
    "assigned": {"assigned", "pending", "picked_up", "failed"},
    "picked_up": {"in_transit", "failed"},
    "in_transit": {"delivered", "failed"},
    "delivered": set(),
    "failed": {"pending"},
}


def _logistics(
    db: Session, organization_id: UUID, user: User, minimum_role: str = Roles.VIEWER
) -> tuple[Organization, Membership]:
    return require_organization(db, organization_id, user, minimum_role, "logistics")


def _run_by(
    db: Session, organization_id: UUID, user: User, function: str
) -> tuple[Organization, Membership]:
    """Managers, and whoever leads the department that does this work."""
    organization, membership = _logistics(db, organization_id, user)
    if not has_role(membership, Roles.MANAGER) and not leads_function(
        db, organization_id, user.public_id, function
    ):
        raise forbidden()
    return organization, membership


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _log(db, organization, user, action, kind, record_id, description) -> None:
    ActivityLogService.log(
        db, organization.id, user.id, action, kind, record_id, description
    )


# --- Vehicles ---------------------------------------------------------------


@router.get("/vehicles", response_model=list[VehicleResponse])
def list_vehicles(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _logistics(db, organization_id, current_user)
    return (
        db.query(LogisticsVehicle)
        .filter(LogisticsVehicle.organization_id == organization_id)
        .order_by(LogisticsVehicle.name, LogisticsVehicle.plate)
        .all()
    )


def _save_vehicle(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise _conflict("There is already a vehicle with this plate.") from error


@router.post(
    "/vehicles", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED
)
def create_vehicle(
    organization_id: UUID,
    data: VehicleInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "fleet")
    vehicle = LogisticsVehicle(organization_id=organization_id, **data.model_dump())
    db.add(vehicle)
    _save_vehicle(db)
    _log(db, organization, current_user, "vehicle_created", "vehicle", vehicle.id,
         f"Added vehicle {vehicle.plate}")
    return vehicle


@router.put("/vehicles/{vehicle_id}", response_model=VehicleResponse)
def update_vehicle(
    organization_id: UUID,
    vehicle_id: UUID,
    data: VehicleInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "fleet")
    lock_organization(db, organization_id)
    vehicle = find_record(db, LogisticsVehicle, organization_id, vehicle_id, "Vehicle")
    for key, value in data.model_dump().items():
        setattr(vehicle, key, value)
    _save_vehicle(db)
    _log(db, organization, current_user, "vehicle_updated", "vehicle", vehicle.id,
         f"Changed vehicle {vehicle.plate}")
    return vehicle


@router.delete("/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(
    organization_id: UUID,
    vehicle_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "fleet")
    lock_organization(db, organization_id)
    vehicle = find_record(db, LogisticsVehicle, organization_id, vehicle_id, "Vehicle")
    if db.query(Delivery.id).filter(Delivery.vehicle_id == vehicle.id).first():
        raise _conflict("This vehicle has deliveries. Mark it as not in use instead.")
    _log(db, organization, current_user, "vehicle_deleted", "vehicle", vehicle.id,
         f"Deleted vehicle {vehicle.plate}")
    db.delete(vehicle)
    db.commit()


# --- Drivers ----------------------------------------------------------------


def _drivers(db: Session, organization_id: UUID):
    """Drivers who are still members with at least the employee role."""
    return (
        db.query(LogisticsDriver)
        .join(
            Membership,
            and_(
                Membership.organization_id == LogisticsDriver.organization_id,
                Membership.user_id == LogisticsDriver.user_id,
            ),
        )
        .join(User, User.public_id == LogisticsDriver.user_id)
        .options(joinedload(LogisticsDriver.user))
        .filter(
            LogisticsDriver.organization_id == organization_id,
            Membership.role.in_(
                [Roles.EMPLOYEE, Roles.MANAGER, Roles.ADMIN, Roles.OWNER]
            ),
        )
        .order_by(User.full_name)
    )


@router.get("/drivers", response_model=list[DriverResponse])
def list_drivers(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _logistics(db, organization_id, current_user)
    return _drivers(db, organization_id).all()


@router.post(
    "/drivers", response_model=DriverResponse, status_code=status.HTTP_201_CREATED
)
def add_driver(
    organization_id: UUID,
    data: DriverInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "fleet")
    lock_organization(db, organization_id)
    member = MembershipRepository.get_by_user_and_organization(
        db, data.user_id, organization_id
    )
    if member is None or not has_role(member, Roles.EMPLOYEE):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A driver must be a member with the employee role or higher.",
        )
    driver = LogisticsDriver(organization_id=organization_id, user_id=data.user_id)
    db.add(driver)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise _conflict("This person is already a driver.") from error
    _log(db, organization, current_user, "driver_added", "driver", driver.id,
         f"Made {driver.full_name} a driver")
    return driver


@router.delete("/drivers/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_driver(
    organization_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "fleet")
    lock_organization(db, organization_id)
    driver = (
        db.query(LogisticsDriver)
        .filter(
            LogisticsDriver.organization_id == organization_id,
            LogisticsDriver.user_id == user_id,
        )
        .first()
    )
    if driver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found."
        )
    if (
        db.query(Delivery.id)
        .filter(
            Delivery.organization_id == organization_id,
            Delivery.driver_id == user_id,
            Delivery.status.in_(ACTIVE),
        )
        .first()
    ):
        raise _conflict("Give this driver's deliveries to someone else first.")
    _log(db, organization, current_user, "driver_removed", "driver", driver.id,
         f"{driver.full_name} is no longer a driver")
    db.delete(driver)
    db.commit()


# --- Deliveries -------------------------------------------------------------


def _visible_deliveries(db: Session, membership: Membership):
    deliveries = (
        db.query(Delivery)
        .options(joinedload(Delivery.driver), joinedload(Delivery.vehicle))
        .filter(Delivery.organization_id == membership.organization_id)
    )
    if not has_role(membership, Roles.MANAGER) and not leads_function(
        db, membership.organization_id, membership.user_id, "dispatch"
    ):
        deliveries = deliveries.filter(Delivery.driver_id == membership.user_id)
    return deliveries


def _delivery(
    db: Session, membership: Membership, delivery_id: UUID, *, lock: bool = False
) -> Delivery:
    if lock:
        lock_organization(db, membership.organization_id)
    delivery = (
        _visible_deliveries(db, membership)
        .filter(Delivery.public_id == delivery_id)
        .first()
    )
    # Do not reveal that someone else's delivery exists.
    if delivery is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Delivery not found."
        )
    return delivery


def _ensure_available(
    db: Session,
    delivery: Delivery,
    start: datetime,
    end: datetime,
    driver_id: UUID | None,
    vehicle: LogisticsVehicle | None,
) -> None:
    """One driver and one vehicle can only do one delivery at a time.

    A delivery that is late and still on the road keeps its driver and
    vehicle busy.
    """
    now = datetime.now(timezone.utc)
    others = db.query(Delivery).filter(
        Delivery.organization_id == delivery.organization_id,
        Delivery.id != delivery.id,
        Delivery.status.in_(ACTIVE),
        Delivery.scheduled_start < end,
        or_(
            Delivery.scheduled_end > start,
            and_(
                Delivery.status.in_(ON_THE_ROAD),
                Delivery.scheduled_end <= now,
                start <= now,
            ),
        ),
    )
    if driver_id and others.filter(Delivery.driver_id == driver_id).first():
        raise _conflict("This driver already has a delivery during that time.")
    if vehicle and others.filter(Delivery.vehicle_id == vehicle.id).first():
        raise _conflict("This vehicle is already in use during that time.")


@router.get("/deliveries", response_model=list[DeliveryResponse])
def list_deliveries(
    organization_id: UUID,
    delivery_status: DeliveryStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _, membership = _logistics(db, organization_id, current_user)
    deliveries = _visible_deliveries(db, membership)
    if delivery_status is not None:
        deliveries = deliveries.filter(Delivery.status == delivery_status)
    return (
        deliveries.order_by(Delivery.scheduled_start.desc(), Delivery.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/my-deliveries", response_model=list[DeliveryResponse])
def my_deliveries(
    organization_id: UUID,
    day_start: AwareDatetime,
    day_end: AwareDatetime,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The driver's own work for one day, plus older work not finished yet."""
    _logistics(db, organization_id, current_user)
    return (
        db.query(Delivery)
        .options(joinedload(Delivery.driver), joinedload(Delivery.vehicle))
        .filter(
            Delivery.organization_id == organization_id,
            Delivery.driver_id == current_user.public_id,
            Delivery.scheduled_start < day_end,
            or_(Delivery.scheduled_end > day_start, Delivery.status.in_(ACTIVE)),
        )
        .order_by(Delivery.scheduled_start, Delivery.id)
        .all()
    )


@router.post(
    "/deliveries", response_model=DeliveryResponse, status_code=status.HTTP_201_CREATED
)
def create_delivery(
    organization_id: UUID,
    data: DeliveryInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _run_by(db, organization_id, current_user, "dispatch")
    delivery = Delivery(
        organization_id=organization_id,
        created_by=current_user.public_id,
        **data.model_dump(),
    )
    db.add(delivery)
    db.commit()
    _log(db, organization, current_user, "delivery_created", "delivery", delivery.id,
         f"Added delivery '{delivery.title}'")
    return delivery


@router.put("/deliveries/{delivery_id}", response_model=DeliveryResponse)
def update_delivery(
    organization_id: UUID,
    delivery_id: UUID,
    data: DeliveryInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _run_by(
        db, organization_id, current_user, "dispatch"
    )
    delivery = _delivery(db, membership, delivery_id, lock=True)
    if delivery.status not in {"pending", "assigned"}:
        raise _conflict("This delivery has started, so it cannot be changed.")
    if delivery.status == "assigned":
        _ensure_available(
            db,
            delivery,
            data.scheduled_start,
            data.scheduled_end,
            delivery.driver_id,
            delivery.vehicle,
        )
    for key, value in data.model_dump().items():
        setattr(delivery, key, value)
    db.commit()
    _log(db, organization, current_user, "delivery_updated", "delivery", delivery.id,
         f"Changed delivery '{delivery.title}'")
    return delivery


@router.delete("/deliveries/{delivery_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_delivery(
    organization_id: UUID,
    delivery_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _run_by(
        db, organization_id, current_user, "dispatch"
    )
    delivery = _delivery(db, membership, delivery_id, lock=True)
    if delivery.status != "pending":
        raise _conflict("Only a delivery that is still pending can be deleted.")
    _log(db, organization, current_user, "delivery_deleted", "delivery", delivery.id,
         f"Deleted delivery '{delivery.title}'")
    db.delete(delivery)
    db.commit()


@router.post("/deliveries/{delivery_id}/assign", response_model=DeliveryResponse)
def assign_delivery(
    organization_id: UUID,
    delivery_id: UUID,
    data: DeliveryAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _run_by(
        db, organization_id, current_user, "dispatch"
    )
    delivery = _delivery(db, membership, delivery_id, lock=True)
    require_step(FLOW, delivery.status, "assigned")
    driver = (
        _drivers(db, organization_id)
        .filter(LogisticsDriver.user_id == data.driver_id)
        .first()
    )
    if driver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found."
        )
    vehicle = find_record(
        db, LogisticsVehicle, organization_id, data.vehicle_id, "Vehicle"
    )
    if not vehicle.is_active:
        raise _conflict("This vehicle is not in use.")
    _ensure_available(
        db,
        delivery,
        delivery.scheduled_start,
        delivery.scheduled_end,
        data.driver_id,
        vehicle,
    )
    new_driver = delivery.driver_id != data.driver_id
    delivery.driver_id = data.driver_id
    delivery.vehicle_id = vehicle.id
    delivery.status = "assigned"
    db.commit()
    _log(db, organization, current_user, "delivery_assigned", "delivery", delivery.id,
         f"Gave '{delivery.title}' to {driver.full_name} with {vehicle.plate}")
    if new_driver and driver.user_id != current_user.public_id:
        NotificationService.create(
            db,
            driver.user,
            title="New delivery for you",
            message=f"{delivery.title}: {delivery.pickup_address} to "
            f"{delivery.dropoff_address}",
            type="delivery",
            reference_id=str(organization_id),
        )
    return delivery


@router.patch("/deliveries/{delivery_id}/status", response_model=DeliveryResponse)
def update_delivery_status(
    organization_id: UUID,
    delivery_id: UUID,
    data: DeliveryStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The driver moves their own delivery on. Managers can do it too.

    "pending" puts a delivery back in the queue, without driver or vehicle.
    "delivered" needs proof, so it has its own address.
    """
    # Only a manager may take a delivery away from its driver or try it again.
    if data.status == "pending":
        organization, membership = _run_by(
            db, organization_id, current_user, "dispatch"
        )
    else:
        organization, membership = _logistics(
            db, organization_id, current_user, Roles.EMPLOYEE
        )
    delivery = _delivery(db, membership, delivery_id, lock=True)
    require_step(FLOW, delivery.status, data.status)
    now = datetime.now(timezone.utc)
    if data.status == "pending":
        delivery.driver_id = None
        delivery.vehicle_id = None
        delivery.failure_reason = None
        delivery.picked_up_at = None
        delivery.finished_at = None
    elif data.status == "picked_up":
        busy = (
            db.query(Delivery.title)
            .filter(
                Delivery.organization_id == organization_id,
                Delivery.id != delivery.id,
                Delivery.status.in_(ON_THE_ROAD),
                or_(
                    Delivery.driver_id == delivery.driver_id,
                    Delivery.vehicle_id == delivery.vehicle_id,
                ),
            )
            .first()
        )
        if busy is not None:
            raise _conflict(
                "Finish the other delivery of this driver or vehicle first."
            )
        delivery.picked_up_at = now
    elif data.status == "failed":
        delivery.failure_reason = data.reason
        delivery.finished_at = now
    delivery.status = data.status
    db.commit()
    _log(db, organization, current_user, "delivery_status_changed", "delivery",
         delivery.id, f"'{delivery.title}': {data.status.replace('_', ' ')}")
    return delivery


@router.post("/deliveries/{delivery_id}/proof", response_model=DeliveryResponse)
def deliver_with_proof(
    organization_id: UUID,
    delivery_id: UUID,
    received_by: str = Form(..., max_length=160),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _logistics(
        db, organization_id, current_user, Roles.EMPLOYEE
    )
    received_by = received_by.strip()
    if not received_by:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Write who received the delivery.",
        )
    require_step(FLOW, _delivery(db, membership, delivery_id).status, "delivered")
    data, extension, _ = upload_service.read_upload(
        photo, MAX_PHOTO_BYTES, upload_service.IMAGE_TYPES
    )
    db.expire_all()
    delivery = _delivery(db, membership, delivery_id, lock=True)
    require_step(FLOW, delivery.status, "delivered")
    storage_key = upload_service.storage.save(data, extension)
    try:
        delivery.received_by = received_by
        delivery.proof_storage_key = storage_key
        delivery.finished_at = datetime.now(timezone.utc)
        delivery.status = "delivered"
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        upload_service.storage.delete(storage_key)
        raise
    _log(db, organization, current_user, "delivery_delivered", "delivery", delivery.id,
         f"Delivered '{delivery.title}'")
    return delivery


@router.get("/deliveries/{delivery_id}/proof")
def download_proof(
    organization_id: UUID,
    delivery_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _, membership = _logistics(db, organization_id, current_user)
    delivery = _delivery(db, membership, delivery_id)
    if delivery.proof_storage_key is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This delivery has no proof yet.",
        )
    extension = delivery.proof_storage_key.rsplit(".", 1)[-1]
    return upload_service.download(
        delivery.proof_storage_key, f"proof-of-delivery.{extension}"
    )


# --- Notes ------------------------------------------------------------------


@router.get(
    "/deliveries/{delivery_id}/notes", response_model=list[DeliveryNoteResponse]
)
def list_notes(
    organization_id: UUID,
    delivery_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _, membership = _logistics(db, organization_id, current_user)
    delivery = _delivery(db, membership, delivery_id)
    return (
        db.query(DeliveryNote)
        .options(joinedload(DeliveryNote.author))
        .filter(DeliveryNote.delivery_id == delivery.id)
        .order_by(DeliveryNote.id)
        .all()
    )


@router.post(
    "/deliveries/{delivery_id}/notes",
    response_model=DeliveryNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_note(
    organization_id: UUID,
    delivery_id: UUID,
    data: DeliveryNoteInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _, membership = _logistics(db, organization_id, current_user, Roles.EMPLOYEE)
    delivery = _delivery(db, membership, delivery_id)
    note = DeliveryNote(
        organization_id=organization_id,
        delivery_id=delivery.id,
        author_id=current_user.public_id,
        body=data.body,
    )
    db.add(note)
    db.commit()
    return note
