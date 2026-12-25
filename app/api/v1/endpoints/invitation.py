from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.organization_repository import OrganizationRepository
from app.core.permissions import require_owner, require_role
from app.core.roles import Roles
from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.repositories.organization_repository import (
    OrganizationRepository,
)
from app.repositories.invitation_repository import (
    InvitationRepository,
)
from app.schemas.invitation import (
    InvitationCreate,
    InvitationLinkResponse,
    InvitationResponse,
)
from app.services.invitation_service import InvitationService
from app.core.rate_limit import (
    invite_create_limiter,
    invite_resend_limiter,
    user_rate_limit,
)
from uuid import UUID

router = APIRouter(
    prefix="/invitations",
    tags=["Invitations"],
)


@router.post(
    "/{organization_id}/invite",
    response_model=InvitationResponse,
    dependencies=[Depends(user_rate_limit(invite_create_limiter))],
)
def invite_user(
    organization_id: UUID,
    data: InvitationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = OrganizationRepository.get_by_public_id(
        db,
        organization_id,
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    if organization.organization_type == "school" and data.role == Roles.STUDENT:
        require_role(
            db,
            organization.public_id,
            current_user,
            Roles.EMPLOYEE,
        )
    else:
        require_owner(
            organization,
            current_user,
        )

    try:
        return InvitationService.create_invitation(
            db,
            organization,
            data,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.get(
    "/{organization_id}",
    response_model=list[InvitationResponse],
)
def list_invitations(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = OrganizationRepository.get_by_public_id(
        db,
        organization_id,
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    # ADMIN, not just VIEWER: invitation rows contain invitee email
    # addresses and raw acceptance tokens, which are more sensitive
    # than typical read-only org data.
    require_role(
        db,
        organization.public_id,
        current_user,
        Roles.ADMIN,
    )

    return InvitationService.list_invitations(
        db,
        organization.public_id,
    )


@router.get(
    "/{invitation_id}/link",
    response_model=InvitationLinkResponse,
)
def get_invitation_link(
    invitation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invitation = InvitationRepository.get_by_public_id(
        db,
        invitation_id,
    )

    if invitation is None:
        raise HTTPException(
            status_code=404,
            detail="Invitation not found",
        )

    if current_user.email.strip().casefold() != invitation.email.strip().casefold():
        organization = OrganizationRepository.get_by_public_id(
            db, invitation.organization_id
        )
        if (
            organization is not None
            and organization.organization_type == "school"
            and invitation.role == Roles.STUDENT
        ):
            require_role(
                db,
                invitation.organization_id,
                current_user,
                Roles.EMPLOYEE,
            )
        else:
            require_role(
                db,
                invitation.organization_id,
                current_user,
                Roles.ADMIN,
            )

    return InvitationLinkResponse(
        acceptance_url=InvitationService.get_invitation_link(invitation),
    )


@router.post(
    "/accept/{token}",
)
def accept_invitation(
    token: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invitation = InvitationRepository.get_by_token(
        db,
        token,
    )

    if invitation is None:
        raise HTTPException(
            status_code=404,
            detail="Invitation not found",
        )

    try:
        return InvitationService.accept_invitation(
            db,
            invitation,
            current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    except PermissionError as e:
        raise HTTPException(
            status_code=403,
            detail=str(e),
        )

@router.delete(
    "/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def cancel_invitation(
    invitation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invitation = InvitationRepository.get_by_public_id(
        db,
        invitation_id,
    )

    if invitation is None:
        raise HTTPException(
            status_code=404,
            detail="Invitation not found",
        )

    organization = OrganizationRepository.get_by_public_id(
        db,
        invitation.organization_id,
    )

    require_owner(
        organization,
        current_user,
    )

    InvitationService.cancel(
        db,
        invitation,
        current_user,
    )

@router.post(
    "/{invitation_id}/resend",
    response_model=InvitationResponse,
    dependencies=[Depends(user_rate_limit(invite_resend_limiter))],
)
def resend_invitation(
    invitation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invitation = InvitationRepository.get_by_public_id(
        db,
        invitation_id,
    )

    if invitation is None:
        raise HTTPException(
            status_code=404,
            detail="Invitation not found",
        )

    organization = OrganizationRepository.get_by_public_id(
       db,
        invitation.organization_id,
    )

    require_owner(
        organization,
        current_user,
    )

    try:
        return InvitationService.resend(
            db,
            invitation,
            current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )