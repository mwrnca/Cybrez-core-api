"""Asking for leave, a purchase or something else, and answering."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.organization_access import find_record, require_organization
from app.core.roles import Roles
from app.core.unit_access import UnitTree, forbidden
from app.database.session import get_db
from app.models.staff_request import StaffRequest
from app.models.user import User
from app.schemas.staff_request import (
    RequestNote,
    RequestReason,
    StaffRequestCreate,
    StaffRequestResponse,
)
from app.services.staff_request_service import StaffRequestService

router = APIRouter(
    prefix="/organizations/{organization_id}/requests", tags=["Requests"]
)


def _describe(db: Session, request: StaffRequest, user: User) -> dict:
    tree = UnitTree(db, request.organization_id)
    return StaffRequestService.describe(db, tree, [request], user.public_id)[0]


def _find(db: Session, organization_id: UUID, request_id: UUID, user: User):
    # Students are not staff, so they do not use this page.
    require_organization(db, organization_id, user, Roles.VIEWER)
    request = find_record(db, StaffRequest, organization_id, request_id, "Request")
    if not StaffRequestService.can_view(
        UnitTree(db, organization_id), request, user.public_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Request not found."
        )
    return request


def _run(db: Session, step, request: StaffRequest, user: User, *args) -> dict:
    try:
        step(db, request, user, *args)
    except PermissionError as error:
        db.rollback()
        raise forbidden(str(error))
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
    return _describe(db, request, user)


@router.get("", response_model=list[StaffRequestResponse])
def list_requests(
    organization_id: UUID,
    box: Literal["mine", "waiting", "all"] = "mine",
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """mine: what I asked. waiting: what I should answer. all: what I may see."""
    require_organization(db, organization_id, current_user, Roles.VIEWER)
    tree = UnitTree(db, organization_id)
    me = current_user.public_id
    query = StaffRequestService.query(db, organization_id)
    if box == "mine":
        found = query.filter(StaffRequest.requester_id == me).limit(limit).all()
    elif box == "waiting":
        found = [
            request
            for request in query.filter(StaffRequest.status == "waiting")
            if me in StaffRequestService.approvers(tree, request)
        ][:limit]
    else:
        found = [
            request
            for request in query
            if StaffRequestService.can_view(tree, request, me)
        ][:limit]
    return StaffRequestService.describe(db, tree, found, me)


@router.post("", response_model=StaffRequestResponse, status_code=status.HTTP_201_CREATED)
def create_request(
    organization_id: UUID,
    data: StaffRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_organization(db, organization_id, current_user, Roles.VIEWER)
    try:
        request = StaffRequestService.create(db, organization_id, current_user, data)
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    return _describe(db, request, current_user)


@router.get("/{request_id}", response_model=StaffRequestResponse)
def get_request(
    organization_id: UUID,
    request_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = _find(db, organization_id, request_id, current_user)
    return _describe(db, request, current_user)


@router.post("/{request_id}/approve", response_model=StaffRequestResponse)
def approve_request(
    organization_id: UUID,
    request_id: UUID,
    data: RequestNote,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = _find(db, organization_id, request_id, current_user)
    return _run(
        db, StaffRequestService.decide, request, current_user, "approved", data.note
    )


@router.post("/{request_id}/reject", response_model=StaffRequestResponse)
def reject_request(
    organization_id: UUID,
    request_id: UUID,
    data: RequestReason,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = _find(db, organization_id, request_id, current_user)
    return _run(
        db, StaffRequestService.decide, request, current_user, "rejected", data.note
    )


@router.post("/{request_id}/send-up", response_model=StaffRequestResponse)
def send_request_up(
    organization_id: UUID,
    request_id: UUID,
    data: RequestNote,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = _find(db, organization_id, request_id, current_user)
    return _run(db, StaffRequestService.send_up, request, current_user, data.note)


@router.post("/{request_id}/cancel", response_model=StaffRequestResponse)
def cancel_request(
    organization_id: UUID,
    request_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request = _find(db, organization_id, request_id, current_user)
    return _run(db, StaffRequestService.cancel, request, current_user)
