"""Shared checks for pages that belong to one organization."""
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import require_role
from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.roles import Roles
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository


def has_role(membership: Membership, minimum_role: str) -> bool:
    return ROLE_HIERARCHY[membership.role] >= ROLE_HIERARCHY[minimum_role]


def require_organization(
    db: Session,
    organization_id: UUID,
    user: User,
    minimum_role: str = Roles.STUDENT,
    organization_type: str | None = None,
) -> tuple[Organization, Membership]:
    """Load the organization and check the user's role in it.

    With ``organization_type`` the organization must also be of that kind, so
    hotel pages answer "not found" for a school, and so on.
    """
    organization = OrganizationRepository.get_by_public_id(db, organization_id)
    if organization is None or (
        organization_type is not None
        and organization.organization_type != organization_type
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )
    membership = require_role(db, organization.public_id, user, minimum_role)
    return organization, membership


def lock_organization(db: Session, organization_id: UUID) -> None:
    """Make bookings in one organization wait for each other.

    Without this, two people pressing "save" together could both pass the
    clash check.
    """
    db.query(Organization.id).filter(
        Organization.public_id == organization_id
    ).with_for_update().first()


def find_record(db: Session, model, organization_id: UUID, public_id: UUID, name: str):
    """Load one record, but only from this organization."""
    record = (
        db.query(model)
        .filter(
            model.public_id == public_id,
            model.organization_id == organization_id,
        )
        .first()
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{name} not found.",
        )
    return record
