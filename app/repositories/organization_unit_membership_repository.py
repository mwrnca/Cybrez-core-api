from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization_unit_membership import (
    OrganizationUnitMembership,
)


class OrganizationUnitMembershipRepository:

    @staticmethod
    def create(
        db: Session,
        membership: OrganizationUnitMembership,
    ):
        db.add(membership)
        db.commit()
        db.refresh(membership)

        return membership

    @staticmethod
    def get(
        db: Session,
        unit_id: int,
        user_id: UUID,
    ):
        return (
            db.query(OrganizationUnitMembership)
            .filter(
                OrganizationUnitMembership.organization_unit_id == unit_id,
                OrganizationUnitMembership.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def get_for_unit(
        db: Session,
        unit_id: int,
    ):
        return (
            db.query(OrganizationUnitMembership)
            .filter(
                OrganizationUnitMembership.organization_unit_id == unit_id,
            )
            .all()
        )

    @staticmethod
    def get_for_user(
        db: Session,
        user_id: UUID,
    ):
        return (
            db.query(OrganizationUnitMembership)
            .filter(
                OrganizationUnitMembership.user_id == user_id,
            )
            .all()
        )

    @staticmethod
    def delete(
        db: Session,
        membership: OrganizationUnitMembership,
    ):
        db.delete(membership)
        db.commit()