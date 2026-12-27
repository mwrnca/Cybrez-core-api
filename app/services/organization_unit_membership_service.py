"""People in departments: who is where, and who leads."""
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.organization_access import lock_organization
from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.roles import Roles
from app.core.unit_access import DEPUTY, HEAD, LEADERS, MEMBER
from app.models.activity_log import ActivityLog
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.school_student import SchoolStudent
from app.models.user import User

POSITION_NAMES = {HEAD: "head", DEPUTY: "deputy", MEMBER: "member"}


def log_unit_change(
    db: Session, unit: OrganizationUnit, actor: User | None, action: str, text: str
) -> None:
    """Write to the audit log, in the same save as the change itself."""
    organization_id = (
        db.query(Organization.id)
        .filter(Organization.public_id == unit.organization_id)
        .scalar()
    )
    db.add(
        ActivityLog(
            organization_id=organization_id,
            user_id=actor.id if actor else None,
            action=action,
            target_type="organization_unit",
            target_id=unit.id,
            description=text,
        )
    )


class OrganizationUnitMembershipService:

    @staticmethod
    def get(db: Session, unit: OrganizationUnit, user_id: UUID):
        return (
            db.query(OrganizationUnitMembership)
            .filter(
                OrganizationUnitMembership.organization_unit_id == unit.id,
                OrganizationUnitMembership.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def check_position(
        db: Session, unit: OrganizationUnit, role: str, position: str,
        user_id: UUID | None = None,
    ) -> None:
        """Explain why this person cannot have this position, if so."""
        if position in LEADERS and ROLE_HIERARCHY[role] < ROLE_HIERARCHY[Roles.EMPLOYEE]:
            raise ValueError(
                "A head or deputy must have the employee role or higher."
            )
        if position != HEAD:
            return
        head = (
            db.query(OrganizationUnitMembership)
            .filter(
                OrganizationUnitMembership.organization_unit_id == unit.id,
                OrganizationUnitMembership.position == HEAD,
            )
            .first()
        )
        if head is not None and head.user_id != user_id:
            raise ValueError(
                f"{unit.name} already has a head: {head.user.full_name}. "
                "Change that person's position first."
            )

    @staticmethod
    def place(
        db: Session,
        unit: OrganizationUnit,
        user_id: UUID,
        position: str = MEMBER,
        job_title: str | None = None,
        actor: User | None = None,
    ) -> OrganizationUnitMembership:
        """Put a member in a department. The caller saves (commits)."""
        lock_organization(db, unit.organization_id)
        membership = (
            db.query(Membership)
            .filter(
                Membership.organization_id == unit.organization_id,
                Membership.user_id == user_id,
            )
            .first()
        )
        if membership is None:
            raise ValueError("User is not a member of this organization")
        if OrganizationUnitMembershipService.get(db, unit, user_id):
            raise ValueError("User is already assigned to this organization unit")
        OrganizationUnitMembershipService.check_position(
            db, unit, membership.role, position, user_id
        )
        has_main = (
            db.query(OrganizationUnitMembership.id)
            .filter(
                OrganizationUnitMembership.organization_id == unit.organization_id,
                OrganizationUnitMembership.user_id == user_id,
                OrganizationUnitMembership.is_main,
            )
            .first()
        )
        placed = OrganizationUnitMembership(
            organization_unit_id=unit.id,
            organization_id=unit.organization_id,
            user_id=user_id,
            position=position,
            job_title=job_title,
            is_main=has_main is None,
        )
        db.add(placed)
        db.flush()
        if placed.is_main:
            OrganizationUnitMembershipService._sync_student(db, placed)
        log_unit_change(
            db, unit, actor, "unit_member_added",
            f"Added {placed.user.full_name} to {unit.name} "
            f"as {POSITION_NAMES[position]}",
        )
        return placed

    @staticmethod
    def add_member(
        db: Session,
        organization_id: UUID,
        unit_public_id: UUID,
        user_public_id: UUID,
        position: str = MEMBER,
        job_title: str | None = None,
        actor: User | None = None,
    ) -> OrganizationUnitMembership:
        unit = (
            db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.public_id == unit_public_id,
                OrganizationUnit.organization_id == organization_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .first()
        )
        if unit is None:
            raise ValueError("Organization unit not found")
        placed = OrganizationUnitMembershipService.place(
            db, unit, user_public_id, position, job_title, actor
        )
        db.commit()
        return placed

    @staticmethod
    def update(
        db: Session,
        unit: OrganizationUnit,
        placed: OrganizationUnitMembership,
        actor: User,
        values: dict,
    ) -> OrganizationUnitMembership:
        lock_organization(db, unit.organization_id)
        db.refresh(placed)
        position = values.get("position")
        if position and position != placed.position:
            role = (
                db.query(Membership.role)
                .filter(
                    Membership.organization_id == unit.organization_id,
                    Membership.user_id == placed.user_id,
                )
                .scalar()
            )
            OrganizationUnitMembershipService.check_position(
                db, unit, role, position, placed.user_id
            )
            placed.position = position
            log_unit_change(
                db, unit, actor, "unit_position_changed",
                f"Made {placed.user.full_name} {POSITION_NAMES[position]} of {unit.name}",
            )
        if "job_title" in values:
            placed.job_title = values["job_title"]
        if values.get("is_main") and not placed.is_main:
            OrganizationUnitMembershipService._clear_main(db, placed)
            placed.is_main = True
            OrganizationUnitMembershipService._sync_student(db, placed)
        db.commit()
        return placed

    @staticmethod
    def main_unit(
        db: Session, organization_id: UUID, user_id: UUID
    ) -> OrganizationUnit | None:
        return (
            db.query(OrganizationUnit)
            .join(
                OrganizationUnitMembership,
                OrganizationUnitMembership.organization_unit_id == OrganizationUnit.id,
            )
            .filter(
                OrganizationUnitMembership.organization_id == organization_id,
                OrganizationUnitMembership.user_id == user_id,
                OrganizationUnitMembership.is_main,
            )
            .first()
        )

    @staticmethod
    def _sync_student(db: Session, placed: OrganizationUnitMembership) -> None:
        """A student's record shows the same department."""
        db.query(SchoolStudent).filter(
            SchoolStudent.organization_id == placed.organization_id,
            SchoolStudent.user_id == placed.user_id,
        ).update({"unit_id": placed.organization_unit_id})

    @staticmethod
    def _clear_main(db: Session, placed: OrganizationUnitMembership) -> None:
        db.query(OrganizationUnitMembership).filter(
            OrganizationUnitMembership.organization_id == placed.organization_id,
            OrganizationUnitMembership.user_id == placed.user_id,
        ).update({"is_main": False})
        db.flush()

    @staticmethod
    def remove(
        db: Session,
        unit: OrganizationUnit,
        placed: OrganizationUnitMembership,
        actor: User | None = None,
    ) -> None:
        lock_organization(db, unit.organization_id)
        user_id, was_main = placed.user_id, placed.is_main
        log_unit_change(
            db, unit, actor, "unit_member_removed",
            f"Removed {placed.user.full_name} from {unit.name}",
        )
        db.delete(placed)
        db.flush()
        if was_main:
            another = (
                db.query(OrganizationUnitMembership)
                .filter(
                    OrganizationUnitMembership.organization_id == unit.organization_id,
                    OrganizationUnitMembership.user_id == user_id,
                )
                .order_by(OrganizationUnitMembership.id)
                .first()
            )
            if another is not None:
                another.is_main = True
                OrganizationUnitMembershipService._sync_student(db, another)
        db.commit()

    @staticmethod
    def drop_positions(db: Session, organization_id: UUID, user_id: UUID) -> None:
        """Keep the person in their departments, but without any lead position."""
        db.query(OrganizationUnitMembership).filter(
            OrganizationUnitMembership.organization_id == organization_id,
            OrganizationUnitMembership.user_id == user_id,
        ).update({"position": MEMBER})

    @staticmethod
    def remove_from_organization(
        db: Session, organization_id: UUID, user_id: UUID
    ) -> None:
        db.query(OrganizationUnitMembership).filter(
            OrganizationUnitMembership.organization_id == organization_id,
            OrganizationUnitMembership.user_id == user_id,
        ).delete()
