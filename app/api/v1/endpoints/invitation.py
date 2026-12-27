from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.organization_repository import OrganizationRepository
from app.core.unit_access import UnitAccess, forbidden, require_unit
from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.invitation import Invitation
from app.models.user import User
from app.repositories.organization_repository import (
    OrganizationRepository,
)
from app.repositories.invitation_repository import (
    InvitationRepository,
)
from app.schemas.invitation import (
    InvitationAccepted,
    InvitationCreate,
    InvitationLinkResponse,
    InvitationPreview,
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


def _require_inviter(db: Session, invitation: Invitation, user: User) -> None:
    """Whoever could send this invitation may also cancel or resend it."""
    access = UnitAccess(db, invitation.organization_id, user)
    if not access.can_invite(
        invitation.organization_unit_id, invitation.role, invitation.position
    ):
        raise forbidden("Only the owner can perform this action.")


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

    unit = (
        require_unit(db, organization.public_id, data.unit_id)
        if data.unit_id
        else None
    )
    access = UnitAccess(db, organization.public_id, current_user)
    if not access.can_invite(unit.id if unit else None, data.role, data.position):
        raise forbidden(
            "You can only invite people into the departments you lead."
            if access.managed
            else "Only the owner can perform this action."
        )

    try:
        return InvitationService.create_invitation(
            db,
            organization,
            data,
            unit,
            current_user,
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

    # Not every member: invitations show email addresses.
    access = UnitAccess(db, organization.public_id, current_user)
    invitations = InvitationService.list_invitations(
        db,
        organization.public_id,
    )
    if access.is_admin:
        return invitations
    if not access.managed:
        raise forbidden()
    return [
        invitation
        for invitation in invitations
        if access.can_invite(
            invitation.organization_unit_id, invitation.role, invitation.position
        )
    ]


@router.get("/preview/{token}", response_model=InvitationPreview)
def preview_invitation(token: str, db: Session = Depends(get_db)):
    """The link itself is the secret, so this works before signing in."""
    invitation = InvitationRepository.get_by_token(db, token)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    return InvitationService.preview(invitation)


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
        access = UnitAccess(db, invitation.organization_id, current_user)
        if not access.is_admin:
            _require_inviter(db, invitation, current_user)

    return InvitationLinkResponse(
        acceptance_url=InvitationService.get_invitation_link(invitation),
    )


@router.post(
    "/accept/{token}",
    response_model=InvitationAccepted,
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
        db.rollback()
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

    _require_inviter(db, invitation, current_user)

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

    _require_inviter(db, invitation, current_user)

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