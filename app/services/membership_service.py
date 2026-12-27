from uuid import UUID

from sqlalchemy.orm import Session

from app.core.roles import Roles
from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.unit_access import MEMBER
from app.models.logistics import Delivery, LogisticsDriver
from app.models.activity_log import ActivityLog
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.school_course import SchoolCourse
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.services.school_student_service import SchoolStudentService
from app.services.staff_request_service import StaffRequestService
from app.services.task_service import TaskService
from app.services.activity_log_service import ActivityLogService
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)


class MembershipService:

    @staticmethod
    def _require_no_duties(db: Session, membership: Membership) -> None:
        """Nobody can go while a course or delivery still depends on them."""
        assigned_course = (
            db.query(SchoolCourse)
            .filter(
                SchoolCourse.organization_id == membership.organization_id,
                SchoolCourse.lecturer_id == membership.user_id,
            )
            .first()
        )
        if assigned_course is not None:
            raise ValueError(
                "Reassign this member's courses before removing them from the organization"
            )
        active_delivery = (
            db.query(Delivery.id)
            .filter(
                Delivery.organization_id == membership.organization_id,
                Delivery.driver_id == membership.user_id,
                Delivery.status.in_(["assigned", "picked_up", "in_transit"]),
            )
            .first()
        )
        if active_delivery is not None:
            raise ValueError(
                "Give this member's deliveries to another driver first"
            )
        # Coming back later must not silently make them a driver again.
        db.query(LogisticsDriver).filter(
            LogisticsDriver.organization_id == membership.organization_id,
            LogisticsDriver.user_id == membership.user_id,
        ).delete()
        OrganizationUnitMembershipService.remove_from_organization(
            db, membership.organization_id, membership.user_id
        )
        StaffRequestService.cancel_all(
            db, membership.organization_id, membership.user_id
        )

    @staticmethod
    def add_member(
        db: Session,
        organization_id: UUID,
        user_id: UUID,
        role: str = Roles.VIEWER,
        granter_role: str | None = None,
        actor: User | None = None,
        unit: OrganizationUnit | None = None,
        position: str = MEMBER,
        job_title: str | None = None,
        commit: bool = True,
    ):
        """Add someone to the organization, and to a department if given.

        Both happen in the same save, or neither does.
        """
        existing = MembershipRepository.get_member(
            db,
            organization_id,
            user_id,
        )

        if existing:
            raise ValueError(
                "User is already a member"
            )

        valid_roles = {
            Roles.VIEWER,
            Roles.EMPLOYEE,
            Roles.MANAGER,
            Roles.ADMIN,
        }
        organization = (
            db.query(Organization)
            .filter(Organization.public_id == organization_id)
            .first()
        )
        if organization is not None and organization.organization_type == "school":
            valid_roles.add(Roles.STUDENT)

        if role not in valid_roles:
            raise ValueError(
                "Invalid role"
            )

        if (
            granter_role is not None
            and ROLE_HIERARCHY[role] > ROLE_HIERARCHY[granter_role]
        ):
            raise ValueError(
                "You cannot grant a role higher than your own"
            )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        user = (
            db.query(User)
            .filter(
                User.public_id == user_id,
            )
            .first()
        )

        if user is None:
            raise ValueError(
                "User not found"
            )

        membership = Membership(
            organization_id=organization.public_id,
            user_id=user.public_id,
            role=role,
        )

        db.add(membership)
        db.flush()
        db.add(
            ActivityLog(
                organization_id=organization.id,
                user_id=(actor or user).id,
                action="member_added",
                target_type="membership",
                target_id=membership.id,
                description=f"Added {user.full_name} as {role}",
            )
        )
        if unit is not None:
            OrganizationUnitMembershipService.place(
                db, unit, user.public_id, position, job_title, actor or user
            )
        if role == Roles.STUDENT:
            SchoolStudentService.ensure(
                db, organization.public_id, user.public_id, unit
            )
        if commit:
            db.commit()
            db.refresh(membership)

        return membership

    @staticmethod
    def get_members(
        db: Session,
        organization_id: UUID,
    ):
        return MembershipRepository.get_members(
            db,
            organization_id,
        )

    @staticmethod
    def update_role(
        db: Session,
        membership: Membership,
        role: str,
        granter_role: str | None = None,
        actor: User | None = None,
    ):
        if membership.role == Roles.OWNER:
            raise ValueError(
                "The owner's role cannot be changed"
            )

        valid_roles = {
            Roles.VIEWER,
            Roles.EMPLOYEE,
            Roles.MANAGER,
            Roles.ADMIN,
        }
        organization = (
            db.query(Organization)
            .filter(Organization.public_id == membership.organization_id)
            .first()
        )
        if organization is not None and organization.organization_type == "school":
            valid_roles.add(Roles.STUDENT)

        if role not in valid_roles:
            raise ValueError(
                "Invalid role"
            )

        if (
            granter_role is not None
            and ROLE_HIERARCHY[role] > ROLE_HIERARCHY[granter_role]
        ):
            raise ValueError(
                "You cannot grant a role higher than your own"
            )

        membership.role = role
        if ROLE_HIERARCHY[role] < ROLE_HIERARCHY[Roles.EMPLOYEE]:
            # A viewer or student cannot lead a department.
            OrganizationUnitMembershipService.drop_positions(
                db, membership.organization_id, membership.user_id
            )

        if role == Roles.STUDENT:
            SchoolStudentService.ensure(
                db,
                membership.organization_id,
                membership.user_id,
                OrganizationUnitMembershipService.main_unit(
                    db, membership.organization_id, membership.user_id
                ),
            )

        membership = MembershipRepository.update(
            db,
            membership,
        )

        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id
                == membership.organization_id,
            )
            .first()
        )

        user = (
            db.query(User)
            .filter(
                User.public_id == membership.user_id,
            )
            .first()
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        if user is None:
            raise ValueError(
                "User not found"
            )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=(actor or user).id,
            action="member_role_updated",
            target_type="membership",
            target_id=membership.id,
            description=(
                f"Changed {user.full_name}'s role to {membership.role}"
            ),
        )

        return membership

    @staticmethod
    def remove_member(
        db: Session,
        membership: Membership,
        actor: User | None = None,
    ):
        if membership.role == Roles.OWNER:
            raise ValueError(
                "The owner cannot be removed"
            )

        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id == membership.organization_id,
            )
            .with_for_update()
            .first()
        )
        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        MembershipService._require_no_duties(db, membership)

        user = (
            db.query(User)
            .filter(
                User.public_id == membership.user_id,
            )
            .first()
        )

        if user is None:
            raise ValueError(
                "User not found"
            )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=(actor or user).id,
            action="member_removed",
            target_type="membership",
            target_id=membership.id,
            description=(
                f"Removed {user.full_name}"
            ),
        )

        organization_id = membership.organization_id
        open_work = TaskService.hand_back_work(db, organization_id, user)
        MembershipRepository.delete(
            db,
            membership,
        )
        TaskService.tell_heads_about(db, organization_id, open_work, user)

    @staticmethod
    def leave_organization(
        db: Session,
        membership: Membership,
    ):
        if membership.role == Roles.OWNER:
            raise ValueError(
                "The organization owner "
                "cannot leave the organization."
            )

        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id
                == membership.organization_id,
            )
            .first()
        )

        user = (
            db.query(User)
            .filter(
                User.public_id == membership.user_id,
            )
            .first()
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        if user is None:
            raise ValueError(
                "User not found"
            )

        MembershipService._require_no_duties(db, membership)

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=user.id,
            action="member_left",
            target_type="membership",
            target_id=membership.id,
            description=(
                f"{user.full_name} "
                "left the organization"
            ),
        )

        organization_id = membership.organization_id
        open_work = TaskService.hand_back_work(db, organization_id, user)
        MembershipRepository.delete(
            db,
            membership,
        )
        TaskService.tell_heads_about(db, organization_id, open_work, user)