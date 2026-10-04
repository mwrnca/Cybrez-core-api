from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.task import Task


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

    @staticmethod
    def create(
        db: Session,
        organization_id: UUID,
        name: str,
        description: str | None = None,
        parent_unit_id: int | None = None,
    ) -> OrganizationUnit:
        unit = OrganizationUnit(
            organization_id=organization_id,
            name=name,
            description=description,
            parent_unit_id=parent_unit_id,
        )

        db.add(unit)
        db.commit()
        db.refresh(unit)

        return unit

    @staticmethod
    def update(
        db: Session,
        unit: OrganizationUnit,
        **values,
    ) -> OrganizationUnit:
        for key, value in values.items():
            setattr(unit, key, value)

        db.commit()
        db.refresh(unit)

        return unit

    @staticmethod
    def delete(
        db: Session,
        unit: OrganizationUnit,
    ) -> None:
        from datetime import datetime, timezone

        for child in unit.children:
            child.parent_unit_id = unit.parent_unit_id

        db.query(Task).filter(
            Task.organization_unit_id == unit.id,
        ).update(
            {Task.organization_unit_id: None},
            synchronize_session=False,
        )
        db.query(OrganizationUnitMembership).filter(
            OrganizationUnitMembership.organization_unit_id == unit.id,
        ).delete(synchronize_session=False)

        unit.deleted_at = datetime.now(timezone.utc)

        db.commit()