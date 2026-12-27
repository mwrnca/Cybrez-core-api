from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.permissions import (
    require_owner,
    require_role,
)
from app.core.roles import Roles
from app.core.task_access import can_view_task
from app.core.unit_access import LEADERS, UnitAccess, forbidden, require_unit
from app.database.session import get_db
from app.models.user import User
from app.repositories.membership_repository import (
    MembershipRepository,
)
from app.repositories.organization_repository import (
    OrganizationRepository,
)
from app.schemas.membership import (
    MembershipCreate,
    MembershipResponse,
    MembershipRoleUpdate,
)
from app.schemas.unit_work import WorkItem
from app.services.invitation_service import InvitationService
from app.services.membership_service import (
    MembershipService,
)
from app.services.task_service import TaskService
from app.services.unit_work_service import work_item


router = APIRouter(
    prefix="/organizations",
    tags=["Memberships"],
)


@router.post(
    "/{organization_id}/members",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    organization_id: UUID,
    data: MembershipCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = (
        OrganizationRepository.get_by_public_id(
            db,
            organization_id,
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    granter_membership = require_role(
        db,
        organization.public_id,
        current_user,
        Roles.MANAGER,
    )

    unit = (
        require_unit(db, organization.public_id, data.unit_id)
        if data.unit_id
        else None
    )
    if data.position in LEADERS and unit is not None:
        access = UnitAccess(db, organization.public_id, current_user)
        if not access.can_appoint(unit.id):
            raise forbidden(f"You cannot choose who leads {unit.name}.")

    try:
        InvitationService.require_department(
            db, organization.public_id, unit, data.role, data.position
        )
        return MembershipService.add_member(
            db=db,
            organization_id=organization.public_id,
            user_id=data.user_id,
            role=data.role,
            granter_role=granter_membership.role,
            actor=current_user,
            unit=unit,
            position=data.position,
            job_title=data.job_title,
        )

    except ValueError as e:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.get(
    "/{organization_id}/members",
    response_model=list[MembershipResponse],
)
def list_members(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = (
        OrganizationRepository.get_by_public_id(
            db,
            organization_id,
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    current_membership = MembershipRepository.get_by_user_and_organization(
        db,
        current_user.public_id,
        organization.public_id,
    )
    if current_membership is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this organization.",
        )
    if current_membership.role == Roles.STUDENT:
        return [current_membership]

    require_role(db, organization.public_id, current_user, Roles.VIEWER)

    return MembershipService.get_members(
        db,
        organization.public_id,
    )


@router.patch(
    "/{organization_id}/members/{user_id}",
    response_model=MembershipResponse,
)
def update_member_role(
    organization_id: UUID,
    user_id: UUID,
    data: MembershipRoleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = (
        OrganizationRepository.get_by_public_id(
            db,
            organization_id,
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    granter_membership = require_role(
        db,
        organization.public_id,
        current_user,
        Roles.ADMIN,
    )

    membership = MembershipRepository.get_member(
        db,
        organization.public_id,
        user_id,
    )

    if membership is None:
        raise HTTPException(
            status_code=404,
            detail="Member not found",
        )

    try:
        return MembershipService.update_role(
            db,
            membership,
            data.role,
            granter_role=granter_membership.role,
            actor=current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.get(
    "/{organization_id}/members/{user_id}/open-work",
    response_model=list[WorkItem],
)
def list_open_work(
    organization_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """What this person still has to do. Look here before they leave."""
    require_role(db, organization_id, current_user, Roles.VIEWER)
    access = UnitAccess(db, organization_id, current_user)
    membership = MembershipRepository.get_member(db, organization_id, user_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found")
    person = db.query(User).filter(User.public_id == user_id).one()
    return [
        work_item(task)
        for task in TaskService.open_work(db, organization_id, person)
        if can_view_task(access, task, current_user)
    ]


@router.delete(
    "/{organization_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    organization_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = (
        OrganizationRepository.get_by_public_id(
            db,
            organization_id,
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    require_owner(
        organization,
        current_user,
    )

    membership = MembershipRepository.get_member(
        db,
        organization.public_id,
        user_id,
    )

    if membership is None:
        raise HTTPException(
            status_code=404,
            detail="Member not found",
        )

    try:
        MembershipService.remove_member(
            db,
            membership,
            actor=current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    return None


@router.delete(
    "/{organization_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
)
def leave_organization(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = (
        OrganizationRepository.get_by_public_id(
            db,
            organization_id,
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    membership = MembershipRepository.get_member(
        db,
        organization.public_id,
        current_user.public_id,
    )

    if membership is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "You are not a member "
                "of this organization"
            ),
        )

    try:
        MembershipService.leave_organization(
            db,
            membership,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    return None