import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.config.settings import settings
from app.core.organization_access import lock_organization
from app.core.roles import Roles
from app.core.unit_access import LEADERS, MEMBER, UnitAccess
from app.models.invitation import Invitation
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.user import User
from app.repositories.invitation_repository import (
    InvitationRepository,
)
from app.repositories.membership_repository import (
    MembershipRepository,
)
from app.repositories.user_repository import UserRepository
from app.schemas.invitation import InvitationCreate
from app.services.activity_log_service import (
    ActivityLogService,
)
from app.services.membership_service import (
    MembershipService,
)
from app.services.notification_service import (
    NotificationService,
)
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)


class InvitationService:

    @staticmethod
    def require_department(
        db: Session,
        organization_id: UUID,
        unit: OrganizationUnit | None,
        role: str,
        position: str = MEMBER,
    ) -> None:
        """Once there are departments, people join one of them."""
        if unit is not None:
            return
        if position in LEADERS:
            raise ValueError("Choose the department this person will lead.")
        if role in (Roles.ADMIN, Roles.MANAGER):
            return  # They work for the whole organization.
        has_units = (
            db.query(OrganizationUnit.id)
            .filter(
                OrganizationUnit.organization_id == organization_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .first()
        )
        if has_units is not None:
            raise ValueError("Choose a department for this person.")

    @staticmethod
    def create_invitation(
        db: Session,
        organization: Organization,
        data: InvitationCreate,
        unit: OrganizationUnit | None = None,
        invited_by: User | None = None,
    ):
        valid_roles = {
            Roles.VIEWER,
            Roles.EMPLOYEE,
            Roles.MANAGER,
            Roles.ADMIN,
        }
        if organization.organization_type == "school":
            valid_roles.add(Roles.STUDENT)

        if data.role not in valid_roles:
            raise ValueError(
                f"'{data.role}' is not a valid role. "
                "Choose viewer, employee, manager, or admin."
            )

        InvitationService.require_department(
            db, organization.public_id, unit, data.role, data.position
        )
        if unit is not None:
            OrganizationUnitMembershipService.check_position(
                db, unit, data.role, data.position
            )

        invitee = UserRepository.get_by_email(
            db,
            data.email,
        )

        if invitee is None and not (
            organization.organization_type == "school"
            and data.role == Roles.STUDENT
        ):
            raise ValueError(
                "No CYBREZ account found for that email. "
                "They'll need to register first before you can invite them."
            )

        if invitee is not None:
            existing_membership = (
                MembershipRepository.get_by_user_and_organization(
                    db,
                    invitee.public_id,
                    organization.public_id,
                )
            )

            if existing_membership is not None:
                raise ValueError(
                    "This person is already a member of the organization."
                )

        invitation = Invitation(
            organization_id=organization.public_id,
            email=data.email,
            role=data.role,
            organization_unit_id=unit.id if unit else None,
            position=data.position,
            job_title=data.job_title,
            invited_by_id=invited_by.public_id if invited_by else None,
            token=secrets.token_urlsafe(32),
            expires_at=(
                datetime.now(timezone.utc)
                + timedelta(days=7)
            ),
        )

        invitation = InvitationRepository.create(
            db,
            invitation,
        )

        if invitee is not None:
            NotificationService.create(
                db,
                invitee,
                title="Workspace invitation",
                message=(
                    f"You've been invited to join "
                    f"{InvitationService.describe(invitation)}."
                ),
                type="invitation",
                reference_id=str(invitation.public_id),
            )

        return invitation

    @staticmethod
    def list_invitations(
        db: Session,
        organization_id,
    ):
        return InvitationRepository.get_by_organization(
            db,
            organization_id,
        )

    @staticmethod
    def get_invitation_link(
        invitation: Invitation,
    ):
        return f"{settings.FRONTEND_URL.rstrip('/')}/invitations/accept/{invitation.token}"

    @staticmethod
    def accept_invitation(
        db: Session,
        invitation: Invitation,
        current_user: User,
    ):
        # Two quick clicks must not both get through.
        lock_organization(db, invitation.organization_id)
        db.refresh(invitation)

        if invitation.accepted:
            raise ValueError(
                "Invitation already accepted"
            )

        expires_at = invitation.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < datetime.now(timezone.utc):
            raise ValueError(
                "Invitation has expired"
            )

        if (
            current_user.email.strip().casefold()
            != invitation.email.strip().casefold()
        ):
            raise PermissionError(
                "This invitation was issued for a different email address"
            )

        unit, position = InvitationService._still_valid_place(db, invitation)
        MembershipService.add_member(
            db=db,
            organization_id=invitation.organization_id,
            user_id=current_user.public_id,
            role=invitation.role,
            unit=unit,
            position=position,
            job_title=invitation.job_title,
            commit=False,
        )

        invitation.accepted = True

        db.commit()
        db.refresh(invitation)

        invitation.placed = (
            invitation.organization_unit_id is None
            or (unit is not None and position == invitation.position)
        )
        if not invitation.placed:
            InvitationService._ask_admins_to_place(
                db, invitation, current_user, unit
            )

        return invitation

    @staticmethod
    def _still_valid_place(
        db: Session, invitation: Invitation
    ) -> tuple[OrganizationUnit | None, str]:
        """Things can change between the invitation and the acceptance."""
        unit = invitation.organization_unit
        if unit is None or unit.deleted_at is not None:
            return None, MEMBER
        if invitation.invited_by is None or not UnitAccess(
            db, invitation.organization_id, invitation.invited_by
        ).can_invite(unit.id, invitation.role, invitation.position):
            return None, MEMBER
        try:
            OrganizationUnitMembershipService.check_position(
                db, unit, invitation.role, invitation.position
            )
        except ValueError:
            return unit, MEMBER
        return unit, invitation.position

    @staticmethod
    def _ask_admins_to_place(
        db: Session,
        invitation: Invitation,
        person: User,
        unit: OrganizationUnit | None,
    ) -> None:
        admins = (
            db.query(User)
            .join(Membership, Membership.user_id == User.public_id)
            .filter(
                Membership.organization_id == invitation.organization_id,
                Membership.role.in_([Roles.OWNER, Roles.ADMIN]),
            )
            .all()
        )
        problem = (
            f"is now a member of {unit.name}, but that department already has a head"
            if unit
            else "is not in a department yet, because the invitation is out of date"
        )
        for admin in admins:
            NotificationService.create(
                db,
                admin,
                title="Please check a new member",
                message=f"{person.full_name} joined and {problem}.",
                type="unit_placement",
                reference_id=str(invitation.organization_id),
            )

    @staticmethod
    def describe(invitation: Invitation) -> str:
        text = f"'{invitation.organization.name}'"
        if invitation.unit_name:
            what = invitation.job_title or invitation.position
            return f"{text}, {invitation.unit_name}, as {what}"
        return f"{text} as {invitation.role}"

    @staticmethod
    def preview(invitation: Invitation) -> dict:
        expires_at = invitation.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return {
            "organization_name": invitation.organization.name,
            "unit_name": invitation.unit_name,
            "position": invitation.position,
            "job_title": invitation.job_title,
            "role": invitation.role,
            "invited_by_name": invitation.invited_by_name,
            "accepted": invitation.accepted,
            "expired": expires_at < datetime.now(timezone.utc),
        }

    @staticmethod
    def cancel(
        db: Session,
        invitation: Invitation,
        current_user: User,
    ):
        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id
                == invitation.organization_id,
            )
            .first()
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="invitation_cancelled",
            target_type="invitation",
            target_id=invitation.id,
            description=(
                f"Cancelled invitation "
                f"for {invitation.email}"
            ),
        )

        InvitationRepository.delete(
            db,
            invitation,
        )

    @staticmethod
    def resend(
        db: Session,
        invitation: Invitation,
        current_user: User,
    ):
        if invitation.accepted:
            raise ValueError(
                "Invitation has already been accepted"
            )

        invitation.token = secrets.token_urlsafe(32)
        invitation.invited_by_id = current_user.public_id

        invitation.expires_at = (
            datetime.now(timezone.utc)
            + timedelta(days=7)
        )

        invitation = InvitationRepository.update(
            db,
            invitation,
        )

        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id
                == invitation.organization_id,
            )
            .first()
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="invitation_resent",
            target_type="invitation",
            target_id=invitation.id,
            description=(
                f"Resent invitation "
                f"to {invitation.email}"
            ),
        )

        existing_user = UserRepository.get_by_email(
            db,
            invitation.email,
        )

        if existing_user is not None:
            NotificationService.create(
                db,
                existing_user,
                title="Workspace invitation (resent)",
                message=(
                    f"Your invitation to join "
                    f"{InvitationService.describe(invitation)} "
                    f"was resent."
                ),
                type="invitation",
                reference_id=str(invitation.public_id),
            )

        return invitation