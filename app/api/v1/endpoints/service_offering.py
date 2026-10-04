from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.service_offering import (
    ServiceOfferingCreate,
    ServiceOfferingResponse,
    ServiceOfferingUpdate,
)
from app.services.service_offering_service import ServiceOfferingService

router = APIRouter(prefix="/services", tags=["Service Offerings"])


@router.get("", response_model=list[ServiceOfferingResponse])
def list_public_services(db: Session = Depends(get_db)):
    return ServiceOfferingService.get_public_list(db)


@router.get("/me", response_model=list[ServiceOfferingResponse])
def list_my_services(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ServiceOfferingService.get_mine(db, current_user)


@router.post("", response_model=ServiceOfferingResponse, status_code=status.HTTP_201_CREATED)
def create_service(
    data: ServiceOfferingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        offering = ServiceOfferingService.create(db, current_user, data)
        return ServiceOfferingService.serialize(offering)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/{public_id}", response_model=ServiceOfferingResponse)
def get_public_service(public_id: UUID, db: Session = Depends(get_db)):
    offering = ServiceOfferingService.get_public(db, public_id)
    if offering is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return offering


@router.patch("/{public_id}", response_model=ServiceOfferingResponse)
def update_service(
    public_id: UUID,
    data: ServiceOfferingUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ServiceOfferingService.update(db, current_user, public_id, data)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.delete("/{public_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(
    public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        ServiceOfferingService.delete(db, current_user, public_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))