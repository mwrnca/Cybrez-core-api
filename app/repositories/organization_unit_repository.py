from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization_unit import OrganizationUnit


class OrganizationUnitRepository:

    @staticmethod
    def get_by_public_id(
        db: Session,
        public_id: UUID,
    ) -> OrganizationUnit | None:
        return (
            db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.public_id == public_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .first()
        )

    @staticmethod
    def get_by_id(
        db: Session,
        unit_id: int,
    ) -> OrganizationUnit | None:
        return (
            db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.id == unit_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .first()
        )

    @staticmethod
    def get_for_organization(
        db: Session,
        organization_id: UUID,
    ) -> list[OrganizationUnit]:
        return (
            db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.organization_id == organization_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .order_by(
                OrganizationUnit.name.asc(),
            )
            .all()
        )
