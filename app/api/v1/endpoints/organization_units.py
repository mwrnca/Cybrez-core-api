"""Departments: the structure of an organization, and the people in it."""
from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.roles import Roles
from app.core.unit_access import (
    HEAD,
    LEADERS,
    MEMBER,
    UnitAccess,
    forbidden,
    require_unit,
)
from app.core.organization_access import require_organization
from app.database.session import get_db
from app.models.membership import Membership
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.user import User
from app.schemas.organization_unit import (
    OrganizationUnitCreate,
    OrganizationUnitResponse,
    OrganizationUnitSetup,
    OrganizationUnitSetupItem,
    OrganizationUnitUpdate,
)
from app.schemas.unit_work import UnitWork
from app.schemas.organization_unit_membership import (
    MyUnitAccess,
    OrganizationUnitMemberAdd,
    OrganizationUnitMemberResponse,
    OrganizationUnitMemberUpdate,
    UnplacedMember,
)
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)
from app.services.organization_unit_service import OrganizationUnitService
from app.services.unit_work_service import UnitWorkService

router = APIRouter(
    prefix="/organizations/{organization_public_id}/units",
    tags=["Organization Units"],
)


def _bad_request(error: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))


def _access(db: Session, organization_id: UUID, user: User) -> UnitAccess:
    require_organization(db, organization_id, user)
    return UnitAccess(db, organization_id, user)


def _require_admin(access: UnitAccess) -> None:
    if not access.is_admin:
        raise forbidden("You do not have permission to change the departments.")


def _describe(
    db: Session, access: UnitAccess, units: list[OrganizationUnit]
) -> list[dict]:
    ids = [unit.id for unit in units]
    counts = dict(
        db.query(
            OrganizationUnitMembership.organization_unit_id,
            func.count(OrganizationUnitMembership.id),
        )
        .filter(OrganizationUnitMembership.organization_unit_id.in_(ids))
        .group_by(OrganizationUnitMembership.organization_unit_id)
        .all()
    )
    leaders = defaultdict(list)
    for placed in (
        db.query(OrganizationUnitMembership)
        .options(joinedload(OrganizationUnitMembership.user))
        .filter(
            OrganizationUnitMembership.organization_unit_id.in_(ids),
            OrganizationUnitMembership.position.in_(LEADERS),
        )
        .order_by(OrganizationUnitMembership.id)
    ):
        leaders[placed.organization_unit_id].append(placed)
    public_ids = dict(
        db.query(OrganizationUnit.id, OrganizationUnit.public_id)
        .filter(OrganizationUnit.id.in_(access.tree.parents))
        .all()
    )

    def leader(placed: OrganizationUnitMembership) -> dict:
        return {
            "user_id": placed.user_id,
            "full_name": placed.user.full_name,
            "job_title": placed.job_title,
        }

    return [
        {
            "public_id": unit.public_id,
            "organization_id": unit.organization_id,
            "parent_unit_id": public_ids.get(unit.parent_unit_id),
            "name": unit.name,
            "description": unit.description,
            "kind": unit.kind,
            "function": unit.function,
            "head": next(
                (leader(p) for p in leaders[unit.id] if p.position == HEAD), None
            ),
            "deputies": [leader(p) for p in leaders[unit.id] if p.position != HEAD],
            "member_count": counts.get(unit.id, 0),
            "can_manage": access.can_manage(unit.id),
            "can_appoint": access.can_appoint(unit.id),
            "created_at": unit.created_at,
            "updated_at": unit.updated_at,
        }
        for unit in units
    ]


def _describe_all(db: Session, organization_id: UUID, user: User) -> list[dict]:
    return _describe(
        db,
        UnitAccess(db, organization_id, user),
        db.query(OrganizationUnit)
        .filter(
            OrganizationUnit.organization_id == organization_id,
            OrganizationUnit.deleted_at.is_(None),
        )
        .order_by(OrganizationUnit.name, OrganizationUnit.id)
        .all(),
    )


@router.get("", response_model=list[OrganizationUnitResponse])
def list_units(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _access(db, organization_public_id, current_user)
    return _describe_all(db, organization_public_id, current_user)


@router.get("/me", response_model=MyUnitAccess)
def get_my_units(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _access(db, organization_public_id, current_user)
    placed = (
        db.query(OrganizationUnitMembership, OrganizationUnit)
        .join(
            OrganizationUnit,
            OrganizationUnit.id == OrganizationUnitMembership.organization_unit_id,
        )
        .filter(
            OrganizationUnitMembership.organization_id == organization_public_id,
            OrganizationUnitMembership.user_id == current_user.public_id,
        )
        .order_by(OrganizationUnitMembership.is_main.desc(), OrganizationUnit.name)
        .all()
    )
    managed = (
        db.query(OrganizationUnit.public_id)
        .filter(OrganizationUnit.id.in_(access.managed))
        .order_by(OrganizationUnit.name)
        .all()
    )
    return {
        "is_admin": access.is_admin,
        "organization_wide": access.org_wide,
        "functions": sorted(
            {access.tree.functions[unit_id] for unit_id in access.managed} - {None}
        ),
        "managed_unit_ids": [public_id for (public_id,) in managed],
        "units": [
            {
                "unit_id": unit.public_id,
                "name": unit.name,
                "position": membership.position,
                "job_title": membership.job_title,
                "is_main": membership.is_main,
            }
            for membership, unit in placed
        ],
    }


@router.get("/work", response_model=UnitWork)
def department_work(
    organization_public_id: UUID,
    unit_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """What a head has to look at. Without unit_id: everything they lead."""
    access = _access(db, organization_public_id, current_user)
    if not access.is_leader:
        raise forbidden("This page is for people who lead a department.")
    unit_ids = set(access.tree.parents) if access.org_wide else access.managed
    if unit_id is not None:
        unit = require_unit(db, organization_public_id, unit_id)
        if not access.can_manage(unit.id):
            raise forbidden("You do not lead this department.")
        unit_ids = access.tree.below([unit.id])
    return UnitWorkService.get(db, access, unit_ids, current_user)


@router.get("/unplaced", response_model=list[UnplacedMember])
def list_unplaced_members(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """People who are "Not in a department yet"."""
    if not _access(db, organization_public_id, current_user).is_leader:
        raise forbidden()
    placed = db.query(OrganizationUnitMembership.user_id).filter(
        OrganizationUnitMembership.organization_id == organization_public_id
    )
    return [
        {
            "user_id": user.public_id,
            "user_full_name": user.full_name,
            "user_email": user.email,
            "role": membership.role,
        }
        for membership, user in db.query(Membership, User)
        .join(User, User.public_id == Membership.user_id)
        .filter(
            Membership.organization_id == organization_public_id,
            Membership.role != Roles.OWNER,
            Membership.user_id.not_in(placed),
        )
        .order_by(User.full_name)
    ]


@router.post(
    "",
    response_model=OrganizationUnitResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_unit(
    organization_public_id: UUID,
    data: OrganizationUnitCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(_access(db, organization_public_id, current_user))
    parent = (
        require_unit(db, organization_public_id, data.parent_unit_id)
        if data.parent_unit_id
        else None
    )
    item = OrganizationUnitSetupItem(**data.model_dump(exclude={"parent_unit_id"}))
    try:
        units = OrganizationUnitService.create(
            db, organization_public_id, current_user, [item], parent
        )
    except ValueError as error:
        db.rollback()
        raise _bad_request(error) from error
    return _describe(db, UnitAccess(db, organization_public_id, current_user), units)[0]


@router.post(
    "/setup",
    response_model=list[OrganizationUnitResponse],
    status_code=status.HTTP_201_CREATED,
)
def set_up_units(
    organization_public_id: UUID,
    data: OrganizationUnitSetup,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create the first structure of an organization in one step."""
    _require_admin(_access(db, organization_public_id, current_user))
    try:
        OrganizationUnitService.create(
            db,
            organization_public_id,
            current_user,
            data.units,
            school_level=data.school_level,
            first_time=True,
        )
    except ValueError as error:
        db.rollback()
        raise _bad_request(error) from error
    return _describe_all(db, organization_public_id, current_user)


@router.put("/{unit_public_id}", response_model=OrganizationUnitResponse)
def update_unit(
    organization_public_id: UUID,
    unit_public_id: UUID,
    data: OrganizationUnitUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(_access(db, organization_public_id, current_user))
    unit = require_unit(db, organization_public_id, unit_public_id)
    parent = (
        require_unit(db, organization_public_id, data.parent_unit_id)
        if data.parent_unit_id
        else None
    )
    values = data.model_dump(exclude_unset=True)
    for key in ("name", "kind"):
        if values.get(key) is None:
            values.pop(key, None)
    try:
        unit = OrganizationUnitService.update(db, unit, current_user, values, parent)
    except ValueError as error:
        raise _bad_request(error) from error
    return _describe(db, UnitAccess(db, organization_public_id, current_user), [unit])[0]


@router.delete("/{unit_public_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_unit(
    organization_public_id: UUID,
    unit_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(_access(db, organization_public_id, current_user))
    unit = require_unit(db, organization_public_id, unit_public_id)
    try:
        OrganizationUnitService.delete(db, unit, current_user)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


# --- People -----------------------------------------------------------------


@router.get(
    "/{unit_public_id}/members", response_model=list[OrganizationUnitMemberResponse]
)
def list_unit_members(
    organization_public_id: UUID,
    unit_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_organization(db, organization_public_id, current_user, Roles.VIEWER)
    unit = require_unit(db, organization_public_id, unit_public_id)
    order = {HEAD: 0, "deputy": 1, MEMBER: 2}
    return sorted(
        db.query(OrganizationUnitMembership)
        .options(joinedload(OrganizationUnitMembership.user))
        .filter(OrganizationUnitMembership.organization_unit_id == unit.id),
        key=lambda placed: (order[placed.position], placed.user.full_name.lower()),
    )


@router.post(
    "/{unit_public_id}/members",
    response_model=OrganizationUnitMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_unit_member(
    organization_public_id: UUID,
    unit_public_id: UUID,
    data: OrganizationUnitMemberAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _access(db, organization_public_id, current_user)
    unit = require_unit(db, organization_public_id, unit_public_id)
    if not access.can_manage(unit.id):
        raise forbidden("You do not have permission to add people to this department.")
    if data.position in LEADERS and not access.can_appoint(unit.id):
        raise forbidden(f"You cannot choose who leads {unit.name}.")
    if not access.org_wide:
        # A head may not take people from someone else's department.
        places = {
            unit_id
            for (unit_id,) in db.query(
                OrganizationUnitMembership.organization_unit_id
            ).filter(
                OrganizationUnitMembership.organization_id == organization_public_id,
                OrganizationUnitMembership.user_id == data.user_id,
            )
        }
        if places and not places & access.managed:
            raise forbidden(
                "This person works in another department. Ask an admin to add them."
            )
    try:
        return OrganizationUnitMembershipService.add_member(
            db,
            organization_public_id,
            unit.public_id,
            data.user_id,
            data.position,
            data.job_title,
            current_user,
        )
    except ValueError as error:
        raise _bad_request(error) from error
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Someone else just changed this department. Try again.",
        ) from error


def _require_placed(
    db: Session, unit: OrganizationUnit, user_id: UUID
) -> OrganizationUnitMembership:
    placed = OrganizationUnitMembershipService.get(db, unit, user_id)
    if placed is None:
        raise _bad_request(
            ValueError("User is not assigned to this organization unit")
        )
    return placed


@router.patch(
    "/{unit_public_id}/members/{user_id}",
    response_model=OrganizationUnitMemberResponse,
)
def update_unit_member(
    organization_public_id: UUID,
    unit_public_id: UUID,
    user_id: UUID,
    data: OrganizationUnitMemberUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _access(db, organization_public_id, current_user)
    unit = require_unit(db, organization_public_id, unit_public_id)
    if not access.can_manage(unit.id):
        raise forbidden()
    placed = _require_placed(db, unit, user_id)
    values = data.model_dump(exclude_unset=True)
    changes_position = data.position is not None and data.position != placed.position
    if changes_position and (
        not access.can_appoint(unit.id)
        or (user_id == current_user.public_id and not access.is_admin)
    ):
        raise forbidden(f"You cannot choose who leads {unit.name}.")
    if data.is_main and not access.org_wide:
        main = (
            db.query(OrganizationUnitMembership.organization_unit_id)
            .filter(
                OrganizationUnitMembership.organization_id == organization_public_id,
                OrganizationUnitMembership.user_id == user_id,
                OrganizationUnitMembership.is_main,
            )
            .scalar()
        )
        if main is not None and main not in access.managed:
            raise forbidden("This person's main department is not yours to change.")
    try:
        return OrganizationUnitMembershipService.update(
            db, unit, placed, current_user, values
        )
    except ValueError as error:
        raise _bad_request(error) from error


@router.delete(
    "/{unit_public_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_unit_member(
    organization_public_id: UUID,
    unit_public_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _access(db, organization_public_id, current_user)
    unit = require_unit(db, organization_public_id, unit_public_id)
    if not access.can_manage(unit.id):
        raise forbidden("You do not have permission to change who is in this department.")
    placed = _require_placed(db, unit, user_id)
    if placed.position in LEADERS and not access.can_appoint(unit.id):
        raise forbidden(f"You cannot choose who leads {unit.name}.")
    OrganizationUnitMembershipService.remove(db, unit, placed, current_user)
