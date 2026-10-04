from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization_unit_membership import (
    OrganizationUnitMembership,
)
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_unit_membership_repository import (
    OrganizationUnitMembershipRepository,
)
from app.repositories.organization_unit_repository import (
    OrganizationUnitRepository,
)


class OrganizationUnitMembershipService:

    @staticmethod
    def add_member(
        db: Session,
        organization_id: UUID,
        unit_public_id: UUID,
        user_public_id: UUID,
    ):
        unit = OrganizationUnitRepository.get_by_public_id(
            db,
            unit_public_id,
        )

        if unit is None:
            raise ValueError("Organization unit not found")

        if unit.organization_id != organization_id:
            raise ValueError(
                "Organization unit does not belong to this organization"
            )

        membership = MembershipRepository.get_by_user_and_organization(
            db,
            user_public_id,
            organization_id,
        )

        if membership is None:
            raise ValueError(
                "User is not a member of this organization"
            )

        existing = OrganizationUnitMembershipRepository.get(
            db,
            unit.id,
            user_public_id,
        )

        if existing:
            raise ValueError(
                "User is already assigned to this organization unit"
            )

        user = (
            db.query(User)
            .filter(User.public_id == user_public_id)
            .first()
        )

        if user is None:
            raise ValueError("User not found")

        unit_membership = OrganizationUnitMembership(
            organization_unit_id=unit.id,
            user_id=user.public_id,
        )

        return OrganizationUnitMembershipRepository.create(
            db,
            unit_membership,
        )

    @staticmethod
    def remove_member(
        db: Session,
        organization_id: UUID,
        unit_public_id: UUID,
        user_public_id: UUID,
    ):
        unit = OrganizationUnitRepository.get_by_public_id(
            db,
            unit_public_id,
        )

        if unit is None:
            raise ValueError("Organization unit not found")

        if unit.organization_id != organization_id:
            raise ValueError(
                "Organization unit does not belong to this organization"
            )

        organization_membership = (
            MembershipRepository.get_by_user_and_organization(
                db,
                user_public_id,
                organization_id,
            )
        )

        if organization_membership is None:
            raise ValueError(
                "User is not a member of this organization"
            )

        membership = OrganizationUnitMembershipRepository.get(
            db,
            unit.id,
            user_public_id,
        )

        if membership is None:
            raise ValueError(
                "User is not assigned to this organization unit"
            )

        OrganizationUnitMembershipRepository.delete(
            db,
            membership,
        )

    @staticmethod
    def get_unit_members(
        db: Session,
        organization_id: UUID,
        unit_public_id: UUID,
    ):
        unit = OrganizationUnitRepository.get_by_public_id(
            db,
            unit_public_id,
        )

        if unit is None or unit.organization_id != organization_id:
            raise ValueError("Organization unit not found")

        return OrganizationUnitMembershipRepository.get_for_unit(
            db,
            unit.id,
        )   