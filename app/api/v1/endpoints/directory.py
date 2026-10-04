from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.repositories.directory_repository import DirectoryRepository
from app.schemas.directory import DirectoryOrganizationCard, DirectoryResponse
from app.services.service_offering_service import ServiceOfferingService


router = APIRouter(
    prefix="/directory",
    tags=["Directory"],
)


@router.get(
    "",
    response_model=DirectoryResponse,
)
def get_directory(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return {
        "services": ServiceOfferingService.get_public_list(db),
        "organizations": DirectoryRepository.get_public_organizations(db),
    }


@router.get(
    "/organizations/{organization_public_id}",
    response_model=DirectoryOrganizationCard,
)
def get_public_organization(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = DirectoryRepository.get_public_organization(
        db,
        organization_public_id,
    )
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization profile not found",
        )
    return organization