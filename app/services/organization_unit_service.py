"""The departments themselves: create, move and delete."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.organization_access import lock_organization
from app.core.unit_access import UnitTree
from app.models.enums import TaskStatus
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.schemas.organization_unit import OrganizationUnitSetupItem
from app.services.organization_unit_membership_service import log_unit_change

MAX_DEPTH = 6
MAX_UNITS = 300


class OrganizationUnitService:

    @staticmethod
    def _check_depth(tree: UnitTree, parent_id: int | None, height: int) -> None:
        if len(tree.chain(parent_id)) + height > MAX_DEPTH:
            raise ValueError(f"Departments can be at most {MAX_DEPTH} levels deep.")

    @staticmethod
    def _height(tree: UnitTree, unit_id: int) -> int:
        return 1 + max(
            (OrganizationUnitService._height(tree, child) for child in tree.children[unit_id]),
            default=0,
        )

    @staticmethod
    def create(
        db: Session,
        organization_id: UUID,
        actor: User,
        items: list[OrganizationUnitSetupItem],
        parent: OrganizationUnit | None = None,
        school_level: str | None = None,
        first_time: bool = False,
    ) -> list[OrganizationUnit]:
        """Create one department, or a whole structure at once."""
        lock_organization(db, organization_id)
        tree = UnitTree(db, organization_id)
        if first_time and tree.parents:
            raise ValueError("This organization already has departments.")
        created: list[OrganizationUnit] = []

        def add(item: OrganizationUnitSetupItem, parent_unit, level: int) -> None:
            if level > MAX_DEPTH:
                raise ValueError(f"Departments can be at most {MAX_DEPTH} levels deep.")
            if len(tree.parents) + len(created) >= MAX_UNITS:
                raise ValueError(f"An organization can have at most {MAX_UNITS} departments.")
            unit = OrganizationUnit(
                organization_id=organization_id,
                parent_unit_id=parent_unit.id if parent_unit else None,
                name=item.name,
                description=item.description,
                kind=item.kind,
                function=item.function,
            )
            db.add(unit)
            db.flush()
            created.append(unit)
            log_unit_change(db, unit, actor, "unit_created", f"Created {unit.name}")
            for child in item.children:
                add(child, unit, level + 1)

        start = len(tree.chain(parent.id)) + 1 if parent else 1
        for item in items:
            add(item, parent, start)
        if school_level is not None:
            db.query(Organization).filter(
                Organization.public_id == organization_id,
                Organization.organization_type == "school",
            ).update({"school_level": school_level})
        db.commit()
        return created

    @staticmethod
    def update(
        db: Session,
        unit: OrganizationUnit,
        actor: User,
        values: dict,
        parent: OrganizationUnit | None = None,
    ) -> OrganizationUnit:
        lock_organization(db, unit.organization_id)
        db.refresh(unit)
        if "parent_unit_id" in values:
            values["parent_unit_id"] = parent.id if parent else None
            if values["parent_unit_id"] != unit.parent_unit_id:
                tree = UnitTree(db, unit.organization_id)
                if parent and unit.id in tree.chain(parent.id):
                    raise ValueError(
                        "A unit cannot be moved beneath one of its descendants."
                    )
                OrganizationUnitService._check_depth(
                    tree,
                    values["parent_unit_id"],
                    OrganizationUnitService._height(tree, unit.id),
                )
                where = f"under {parent.name}" if parent else "to the top"
                log_unit_change(
                    db, unit, actor, "unit_moved", f"Moved {unit.name} {where}"
                )
        if values.get("name") and values["name"] != unit.name:
            log_unit_change(
                db, unit, actor, "unit_renamed",
                f"Renamed {unit.name} to {values['name']}",
            )
        for key, value in values.items():
            setattr(unit, key, value)
        db.commit()
        return unit

    @staticmethod
    def blockers(db: Session, unit: OrganizationUnit) -> list[str]:
        """What must be moved before this department can go."""

        def count(query, one: str, many: str) -> list[str]:
            number = query.count()
            return [f"{number} {one if number == 1 else many}"] if number else []

        return [
            *count(
                db.query(OrganizationUnitMembership.id).filter(
                    OrganizationUnitMembership.organization_unit_id == unit.id
                ),
                "person", "people",
            ),
            *count(
                db.query(OrganizationUnit.id).filter(
                    OrganizationUnit.parent_unit_id == unit.id,
                    OrganizationUnit.deleted_at.is_(None),
                ),
                "department under it", "departments under it",
            ),
            *count(
                db.query(Task.id).filter(
                    Task.organization_unit_id == unit.id,
                    Task.deleted_at.is_(None),
                    Task.is_archived.is_(False),
                    Task.status != TaskStatus.done,
                ),
                "open task", "open tasks",
            ),
        ]

    @staticmethod
    def delete(db: Session, unit: OrganizationUnit, actor: User) -> None:
        lock_organization(db, unit.organization_id)
        blockers = OrganizationUnitService.blockers(db, unit)
        if blockers:
            raise ValueError(
                f"{unit.name} still has {', '.join(blockers)}. Move them first."
            )
        db.query(Task).filter(Task.organization_unit_id == unit.id).update(
            {Task.organization_unit_id: None}, synchronize_session=False
        )
        db.query(Project).filter(Project.organization_unit_id == unit.id).update(
            {Project.organization_unit_id: None}, synchronize_session=False
        )
        unit.deleted_at = datetime.now(timezone.utc)
        unit.deleted_by = actor.id
        log_unit_change(db, unit, actor, "unit_deleted", f"Deleted {unit.name}")
        db.commit()
