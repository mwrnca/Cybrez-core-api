import re
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.roles import Roles
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.repositories.membership_repository import (
    MembershipRepository,
)
from app.repositories.organization_repository import (
    OrganizationRepository,
)
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationUpdate,
)
from app.services.activity_log_service import (
    ActivityLogService,
)


class OrganizationService:

    @staticmethod
    def generate_slug(name: str) -> str:
        slug = name.lower()

        slug = re.sub(
            r"[^a-z0-9\s-]",
            "",
            slug,
        )

        slug = re.sub(
            r"\s+",
            "-",
            slug,
        )

        slug = re.sub(
            r"-+",
            "-",
            slug,
        )

        return slug.strip("-")

    @staticmethod
    def create(
        db: Session,
        current_user: User,
        data: OrganizationCreate,
    ):
        slug = OrganizationService.generate_slug(
            data.name
        )

        existing = OrganizationRepository.get_by_slug(
            db,
            slug,
        )

        if existing:
            raise ValueError(
                "Slug already exists"
            )

        organization = Organization(
            name=data.name,
            slug=slug,
            description=data.description,
            logo_url=data.logo_url,
            is_directory_visible=data.is_directory_visible,
            organization_type=data.organization_type.value,
            owner_id=current_user.public_id,
        )

        organization = OrganizationRepository.create(
            db,
            organization,
        )

        membership = Membership(
            organization_id=organization.public_id,
            user_id=current_user.public_id,
            role=Roles.OWNER,
        )

        MembershipRepository.create(
            db,
            membership,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="organization_created",
            target_type="organization",
            target_id=organization.id,
            description=(
                f"Created organization "
                f"'{organization.name}'"
            ),
        )

        return organization

    @staticmethod
    def get_all(
        db: Session,
        current_user: User,
    ):
        return OrganizationRepository.get_all_for_user(
            db,
            current_user.public_id,
        )   

    @staticmethod
    def get_by_public_id(
        db: Session,
        public_id: UUID,
        current_user: User,
    ):
        organization = (
            OrganizationRepository.get_by_public_id(
                db,
                public_id,
            )
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        membership = MembershipRepository.get_by_user_and_organization(
            db,
            current_user.public_id,
            organization.public_id,
        )   

        if membership is None:
            raise PermissionError(
                "You are not a member of this organization"
            )

        return organization

    @staticmethod
    def update(
        db: Session,
        organization_id: UUID,
        current_user: User,
        data: OrganizationUpdate,
    ):
        organization = (
            OrganizationRepository.get_by_public_id(
                db,
                organization_id,
            )
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        if organization.owner_id != current_user.public_id:
            raise PermissionError(
                "You are not the owner"
            )

        if data.name is not None:
            slug = OrganizationService.generate_slug(
                data.name
            )

            existing = OrganizationRepository.get_by_slug(
                db,
                slug,
            )

            if (
                existing
                and existing.id != organization.id
            ):
                raise ValueError(
                    "Organization name already exists."
                )

            organization.name = data.name
            organization.slug = slug

        if "description" in data.model_fields_set:
            organization.description = data.description

        if "logo_url" in data.model_fields_set:
            organization.logo_url = data.logo_url

        if data.is_directory_visible is not None:
            organization.is_directory_visible = data.is_directory_visible

        if data.organization_type is not None:
            organization.organization_type = data.organization_type.value

        if data.school_level is not None:
            organization.school_level = data.school_level

        organization = OrganizationRepository.update(
            db,
            organization,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="organization_updated",
            target_type="organization",
            target_id=organization.id,
            description=(
                f"Updated organization "
                f"'{organization.name}'"
            ),
        )

        return organization

    @staticmethod
    def delete(
        db: Session,
        organization_id: UUID,
        current_user: User,
    ):
        organization = (
            OrganizationRepository.get_by_public_id(
                db,
                organization_id,
            )
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        if organization.owner_id != current_user.public_id:
            raise PermissionError(
                "You are not the owner"
            )

        OrganizationRepository.delete(
            db,
            organization,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="organization_deleted",
            target_type="organization",
            target_id=organization.id,
            description=(
                f"Deleted organization "
                f"'{organization.name}'"
            ),
        )

    @staticmethod
    def restore(
        db: Session,
        organization_id: UUID,
        current_user: User,
    ):
        organization = (
            OrganizationRepository.get_by_public_id(
                db,
                organization_id,
                include_deleted=True,
            )
        )

        if organization is None:
            raise ValueError(
                "Organization not found"
            )

        if organization.deleted_at is None:
            raise ValueError(
                "Organization is not deleted"
            )

        if organization.owner_id != current_user.public_id:
            raise PermissionError(
                "You are not the owner"
            )

        organization = OrganizationRepository.restore(
            db,
            organization,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="organization_restored",
            target_type="organization",
            target_id=organization.id,
            description=(
                f"Restored organization "
                f"'{organization.name}'"
            ),
        )

        return organization