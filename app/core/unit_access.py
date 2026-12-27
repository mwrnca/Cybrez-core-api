"""Who may do what in a department.

There are two kinds of rights, and they are kept apart:

* The organization role (owner, admin, manager, ...) works everywhere.
* A position (head or deputy) works in one department and all below it.

Every endpoint that needs to know about departments asks this file.
"""
from collections import defaultdict
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.roles import Roles
from app.models.membership import Membership
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.user import User

HEAD = "head"
DEPUTY = "deputy"
MEMBER = "member"
LEADERS = (HEAD, DEPUTY)


class UnitTree:
    """The departments of one organization, and who leads them."""

    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id
        self.parents: dict[int, int | None] = {}
        self.functions: dict[int, str | None] = {}
        for unit_id, parent_id, function in db.query(
            OrganizationUnit.id,
            OrganizationUnit.parent_unit_id,
            OrganizationUnit.function,
        ).filter(
            OrganizationUnit.organization_id == organization_id,
            OrganizationUnit.deleted_at.is_(None),
        ):
            self.parents[unit_id] = parent_id
            self.functions[unit_id] = function
        self.children: dict[int | None, list[int]] = defaultdict(list)
        for unit_id, parent_id in self.parents.items():
            self.children[parent_id].append(unit_id)
        self.leaders: dict[int, dict[UUID, str]] = defaultdict(dict)
        for unit_id, user_id, position in db.query(
            OrganizationUnitMembership.organization_unit_id,
            OrganizationUnitMembership.user_id,
            OrganizationUnitMembership.position,
        ).filter(
            OrganizationUnitMembership.organization_id == organization_id,
            OrganizationUnitMembership.position.in_(LEADERS),
        ):
            self.leaders[unit_id][user_id] = position
        self.roles: dict[UUID, str] = dict(
            db.query(Membership.user_id, Membership.role)
            .filter(Membership.organization_id == organization_id)
            .all()
        )

    def chain(self, unit_id: int | None) -> list[int]:
        """This department, then the one above it, up to the top."""
        found: list[int] = []
        while unit_id in self.parents and unit_id not in found:
            found.append(unit_id)
            unit_id = self.parents[unit_id]
        return found

    def below(self, unit_ids) -> set[int]:
        """These departments and everything under them."""
        found: set[int] = set()
        waiting = [unit_id for unit_id in unit_ids if unit_id in self.parents]
        while waiting:
            unit_id = waiting.pop()
            if unit_id not in found:
                found.add(unit_id)
                waiting.extend(self.children[unit_id])
        return found

    def has_role(self, user_id: UUID, minimum: str) -> bool:
        role = self.roles.get(user_id)
        return role is not None and ROLE_HIERARCHY[role] >= ROLE_HIERARCHY[minimum]

    def led_by(self, user_id: UUID, positions=LEADERS) -> set[int]:
        return {
            unit_id
            for unit_id, leaders in self.leaders.items()
            if leaders.get(user_id) in positions
        }

    def managed_by(self, user_id: UUID) -> set[int]:
        """Departments this person runs because of a position in them."""
        return self.below(self.led_by(user_id))

    # --- Approving ---------------------------------------------------------

    def _levels(self, unit_id: int | None, person_id: UUID) -> list[set[UUID]]:
        """Who may approve this person's work, the nearest first.

        Nobody is approved by themselves, or by someone they lead.
        """
        chain = self.chain(unit_id)
        own = [i for i, unit in enumerate(chain) if person_id in self.leaders[unit]]
        levels: list[set[UUID]] = []
        start = 0
        if own:
            top = own[-1]
            start = top + 1
            if self.leaders[chain[top]][person_id] == DEPUTY:
                levels.append(self._with(chain[top], (HEAD,)))
        levels.extend(self._with(unit, LEADERS) for unit in chain[start:])
        levels.append(
            {
                user_id
                for user_id in self.roles
                if self.has_role(user_id, Roles.ADMIN)
            }
        )
        if self.has_role(person_id, Roles.MANAGER):
            # Someone who works for the whole organization is above every head.
            levels = levels[-1:]
        return [level - {person_id} for level in levels]

    def _with(self, unit_id: int, positions) -> set[UUID]:
        return {
            user_id
            for user_id, position in self.leaders[unit_id].items()
            if position in positions and user_id in self.roles
        }

    def approvers(self, unit_id: int | None, person_id: UUID) -> set[UUID]:
        """The nearest people who can approve. Empty only if nobody is left."""
        return next((level for level in self._levels(unit_id, person_id) if level), set())

    def can_approve(self, user_id: UUID, unit_id: int | None, person_id: UUID) -> bool:
        if user_id == person_id:
            return False
        if any(user_id in level for level in self._levels(unit_id, person_id)):
            return True
        # An organization-wide manager is above every head, but not above
        # another manager.
        return self.has_role(user_id, Roles.MANAGER) and not self.has_role(
            person_id, Roles.MANAGER
        )


class UnitAccess:
    """What one person may do with the departments of one organization."""

    def __init__(self, db: Session, organization_id: UUID, user: User):
        self.user_id = user.public_id
        self.tree = UnitTree(db, organization_id)
        self.role = self.tree.roles.get(user.public_id)
        self.is_admin = self.tree.has_role(user.public_id, Roles.ADMIN)
        self.org_wide = self.tree.has_role(user.public_id, Roles.MANAGER)
        self.managed = self.tree.managed_by(user.public_id) if self.role else set()

    def can_manage(self, unit_id: int | None) -> bool:
        return self.org_wide or unit_id in self.managed

    def can_appoint(self, unit_id: int) -> bool:
        """Choose the head and deputies of this department."""
        if self.is_admin:
            return True
        above = self.tree.chain(unit_id)[1:]
        return bool(self.tree.led_by(self.user_id, (HEAD,)).intersection(above))

    def can_admit_students(self, unit_id: int | None) -> bool:
        """The Registry admits everywhere, a head only in their own part."""
        return (
            self.is_admin
            or self.has_function("registry")
            or (unit_id is not None and unit_id in self.managed)
        )

    def has_function(self, function: str) -> bool:
        """Lead a department that does this work, or one above it."""
        return any(
            self.tree.functions.get(unit_id) == function for unit_id in self.managed
        )

    def can_invite(self, unit_id: int | None, role: str, position: str) -> bool:
        if role == Roles.STUDENT:
            return position == MEMBER and self.can_admit_students(unit_id)
        if self.role == Roles.OWNER:
            return True
        return (
            unit_id is not None
            and unit_id in self.managed
            and role in (Roles.EMPLOYEE, Roles.VIEWER)
            and (position == MEMBER or self.can_appoint(unit_id))
        )

    @property
    def is_leader(self) -> bool:
        return self.org_wide or bool(self.managed)


def leads_function(
    db: Session, organization_id: UUID, user_id: UUID, function: str
) -> bool:
    """The head or deputy of, for example, the dispatch department.

    It uses the hidden function key, so renaming the department is safe.
    """
    tree = UnitTree(db, organization_id)
    return any(tree.functions.get(id_) == function for id_ in tree.managed_by(user_id))


def managed_unit_ids(db: Session, user: User) -> set[int]:
    """Departments this person leads, in every organization together."""
    organization_ids = {
        organization_id
        for (organization_id,) in db.query(OrganizationUnitMembership.organization_id)
        .join(
            Membership,
            (Membership.organization_id == OrganizationUnitMembership.organization_id)
            & (Membership.user_id == OrganizationUnitMembership.user_id),
        )
        .filter(
            OrganizationUnitMembership.user_id == user.public_id,
            OrganizationUnitMembership.position.in_(LEADERS),
        )
    }
    found: set[int] = set()
    for organization_id in organization_ids:
        found |= UnitTree(db, organization_id).managed_by(user.public_id)
    return found


def require_unit(db: Session, organization_id: UUID, unit_id: UUID) -> OrganizationUnit:
    """Load a department, but only from this organization."""
    unit = (
        db.query(OrganizationUnit)
        .filter(
            OrganizationUnit.public_id == unit_id,
            OrganizationUnit.organization_id == organization_id,
            OrganizationUnit.deleted_at.is_(None),
        )
        .first()
    )
    if unit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Department not found."
        )
    return unit


def forbidden(message: str = "You do not have permission.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)
