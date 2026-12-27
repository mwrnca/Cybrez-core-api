from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_user
from app.core.permissions import (
    require_role,
)
from app.core.roles import Roles
from app.core.unit_access import UnitAccess, forbidden, require_unit
from app.database.session import get_db
from app.models.project import Project
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.project import (
    ProjectCompleteRequest,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
)
from app.services.project_service import ProjectService

router = APIRouter(
    prefix="/projects",
    tags=["Projects"],
)


def _require_manage(db: Session, project: Project, user: User) -> None:
    """Managers, and the head or deputy of the project's department."""
    access = UnitAccess(db, project.organization_id, user)
    if not access.can_manage(project.organization_unit_id):
        raise forbidden()


@router.post(
    "/{project_public_id}/complete",
    response_model=ProjectResponse,
)
def complete_project(
    project_public_id: UUID,
    data: ProjectCompleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    _require_manage(db, project, current_user)

    try:
        return ProjectService.complete(
            db,
            project,
            current_user,
            data,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{organization_public_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_project(
    organization_public_id: UUID,
    data: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = OrganizationRepository.get_by_public_id(
        db,
        organization_public_id,
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    unit = (
        require_unit(db, organization.public_id, data.unit_id)
        if data.unit_id
        else None
    )
    access = UnitAccess(db, organization.public_id, current_user)
    if not access.can_manage(unit.id if unit else None):
        raise forbidden(
            "Choose one of the departments you lead."
            if access.managed
            else "You do not have permission."
        )

    return ProjectService.create(
        db,
        organization,
        current_user,
        data,
        unit,
    )


@router.get(
    "/organization/{organization_public_id}",
    response_model=list[ProjectResponse],
)
def list_projects(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = OrganizationRepository.get_by_public_id(
        db,
        organization_public_id,
    )

    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    require_role(
        db,
        organization.public_id,
        current_user,
        Roles.VIEWER,
    )

    return ProjectService.get_all(
        db,
        organization.public_id,
    )


@router.put(
    "/{project_public_id}",
    response_model=ProjectResponse,
)
def update_project(
    project_public_id: UUID,
    data: ProjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    _require_manage(db, project, current_user)

    return ProjectService.update(
        db,
        project,
        current_user,
        data,
    )

@router.get(
    "/{project_public_id}",
    response_model=ProjectResponse,
)
def get_project(
    project_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    require_role(
        db,
        project.organization_id,
        current_user,
        Roles.VIEWER,
    )

    return project


@router.delete(
    "/{project_public_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_project(
    project_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    require_role(
        db,
        project.organization_id,
        current_user,
        Roles.ADMIN,
    )

    ProjectService.delete(
        db,
        project,
        current_user,
    )


@router.post(
    "/{project_public_id}/restore",
    response_model=ProjectResponse,
)
def restore_project(
    project_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
        include_deleted=True,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    organization = project.organization

    require_role(
        db,
        organization.public_id,
        current_user,
        Roles.MANAGER,
    )

    try:
        return ProjectService.restore(
            db,
            project,
            current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.post(
    "/{project_public_id}/archive",
    response_model=ProjectResponse,
)
def archive_project(
    project_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    _require_manage(db, project, current_user)

    try:
        return ProjectService.archive(
            db,
            project,
            current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.post(
    "/{project_public_id}/unarchive",
    response_model=ProjectResponse,
)
def unarchive_project(
    project_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = ProjectRepository.get_by_public_id(
        db,
        project_public_id,
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    _require_manage(db, project, current_user)

    try:
        return ProjectService.unarchive(
            db,
            project,
            current_user,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

        