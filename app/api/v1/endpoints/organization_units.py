from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.membership import Membership
from app.models.organization_unit import OrganizationUnit
from app.models.user import User
from app.repositories.organization_unit_repository import (
    OrganizationUnitRepository,
)
from app.schemas.organization_unit import (
    OrganizationUnitCreate,
    OrganizationUnitResponse,
    OrganizationUnitUpdate,
)

from app.core.roles import Roles
from app.repositories.organization_unit_membership_repository import (
    OrganizationUnitMembershipRepository,
)
from app.schemas.organization_unit_membership import (
    OrganizationUnitMemberAdd,
    OrganizationUnitMemberResponse,
)
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)


router = APIRouter(
    prefix="/organizations/{organization_public_id}/units",
    tags=["Organization Units"],
)


def _require_membership(
    db: Session,
    user: User,
    organization_id: UUID,
) -> Membership:
    membership = (
        db.query(Membership)
        .filter(
            Membership.organization_id == organization_id,
            Membership.user_id == user.public_id,
        )
        .first()
    )

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization.",
        )

    return membership


@router.get(
    "",
    response_model=list[OrganizationUnitResponse],
)
def list_units(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    return OrganizationUnitRepository.get_for_organization(
        db,
        organization_public_id,
    )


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
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage organization units.",
        )

    parent_id = None

    if data.parent_unit_id:
        parent = OrganizationUnitRepository.get_by_public_id(
            db,
            data.parent_unit_id,
        )

        if not parent or parent.organization_id != organization_public_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Parent unit does not belong to this organization.",
            )

        parent_id = parent.id

    return OrganizationUnitRepository.create(
        db,
        organization_id=organization_public_id,
        name=data.name,
        description=data.description,
        parent_unit_id=parent_id,
    )


@router.put(
    "/{unit_public_id}",
    response_model=OrganizationUnitResponse,
)
def update_unit(
    organization_public_id: UUID,
    unit_public_id: UUID,
    data: OrganizationUnitUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage organization units.",
        )

    unit = OrganizationUnitRepository.get_by_public_id(
        db,
        unit_public_id,
    )

    if not unit or unit.organization_id != organization_public_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization unit not found.",
        )

    values = {}
    if data.name is not None:
        values["name"] = data.name
    if "description" in data.model_fields_set:
        values["description"] = data.description

    if "parent_unit_id" in data.model_fields_set:
        parent_id = None
        if data.parent_unit_id:
            parent = OrganizationUnitRepository.get_by_public_id(
                db,
                data.parent_unit_id,
            )

            if not parent or parent.organization_id != organization_public_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Parent unit does not belong to this organization.",
                )

            ancestor = parent
            visited = set()
            while ancestor and ancestor.id not in visited:
                if ancestor.id == unit.id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="A unit cannot be moved beneath one of its descendants.",
                    )
                visited.add(ancestor.id)
                ancestor = ancestor.parent

            parent_id = parent.id

        values["parent_unit_id"] = parent_id

    if not values:
        return unit

    return OrganizationUnitRepository.update(
        db,
        unit,
        **values,
    )


@router.delete(
    "/{unit_public_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_unit(
    organization_public_id: UUID,
    unit_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage organization units.",
        )

    unit = OrganizationUnitRepository.get_by_public_id(
        db,
        unit_public_id,
    )

    if not unit or unit.organization_id != organization_public_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization unit not found.",
        )

    OrganizationUnitRepository.delete(db, unit)

@router.get(
    "/{unit_public_id}/members",
    response_model=list[OrganizationUnitMemberResponse],
)
def list_unit_members(
    organization_public_id: UUID,
    unit_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission.",
        )

    unit = OrganizationUnitRepository.get_by_public_id(
        db,
        unit_public_id,
    )

    if unit is None or unit.organization_id != organization_public_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization unit not found.",
        )

    members = (
        OrganizationUnitMembershipRepository.get_for_unit(
            db,
            unit.id,
        )
    )

    return members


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
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role not in {
        Roles.OWNER,
        Roles.ADMIN,
        Roles.MANAGER,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to assign members to units.",
        )

    try:
        return OrganizationUnitMembershipService.add_member(
            db=db,
            organization_id=organization_public_id,
            unit_public_id=unit_public_id,
            user_public_id=data.user_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.delete(
    "/{unit_public_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_unit_member(
    organization_public_id: UUID,
    unit_public_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _require_membership(
        db,
        current_user,
        organization_public_id,
    )

    if membership.role not in {
        Roles.OWNER,
        Roles.ADMIN,
        Roles.MANAGER,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage unit members.",
        )

    try:
        OrganizationUnitMembershipService.remove_member(
            db=db,
            organization_id=organization_public_id,
            unit_public_id=unit_public_id,
            user_public_id=user_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    return None