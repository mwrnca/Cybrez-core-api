from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.task_access import can_approve_task, require_task_view
from app.core.unit_access import UnitAccess
from app.database.session import get_db

from app.models.task import Task
from app.models.user import User

from app.repositories.organization_unit_repository import (
    OrganizationUnitRepository,
)

from app.schemas.task_workspace import (
    TaskWorkspaceResponse,
    WorkspaceOrganization,
    WorkspacePerson,
    WorkspaceProject,
    WorkspaceUnit,
)

from app.repositories.activity_log_repository import ActivityLogRepository
from app.repositories.activity_log_repository import ActivityLogRepository
from app.repositories.task_repository import TaskRepository

from app.schemas.task import TaskResponse
from app.services.task_service import TaskService
router = APIRouter(
    prefix="/tasks",
    tags=["Task Workspace"],
)

def _get_task_for_user(
    db: Session,
    task_public_id: UUID,
    current_user: User,
) -> Task:
    task = (
        db.query(Task)
        .filter(
            Task.public_id == task_public_id,
            Task.deleted_at.is_(None),
        )
        .first()
    )

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    require_task_view(db, task, current_user)
    return task


@router.get(
    "/me",
    response_model=list[TaskResponse],
)
def get_my_tasks(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return TaskRepository.get_by_assignee(
        db,
        current_user.id,
    )


@router.get(
    "/{task_public_id}/workspace",
    response_model=TaskWorkspaceResponse,
)
def get_task_workspace(
    task_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = _get_task_for_user(
        db,
        task_public_id,
        current_user,
    )

    organization = task.project.organization
    access = UnitAccess(db, organization.public_id, current_user)

    units = OrganizationUnitRepository.get_for_organization(
        db,
        organization.public_id,
    )

    unit_map = {
        unit.id: unit
        for unit in units
    }

    def serialize_unit(unit):
        if unit is None:
            return None

        parent_public_id = None

        if unit.parent_unit_id:
            parent = unit_map.get(unit.parent_unit_id)

            if parent:
                parent_public_id = parent.public_id

        return WorkspaceUnit(
            public_id=unit.public_id,
            name=unit.name,
            description=unit.description,
            parent_unit_id=parent_public_id,
        )

    current_unit = None

    if task.organization_unit_id:
        current_unit = unit_map.get(
            task.organization_unit_id
        )

    return TaskWorkspaceResponse(
        task_public_id=task.public_id,
        title=task.title,
        description=task.description,
        status=(
            task.status.value
            if hasattr(task.status, "value")
            else str(task.status)
        ),
        priority=(
            task.priority.value
            if hasattr(task.priority, "value")
            else str(task.priority)
        ),
        due_date=task.due_date,
        is_archived=task.is_archived,

        project=WorkspaceProject(
            public_id=task.project.public_id,
            name=task.project.name,
            description=task.project.description,
        ),

        project_completed=task.project.is_completed,
        workspace_blocks=(
            task.project.workspace_snapshot.get(str(task.public_id))
            if task.project.workspace_snapshot
            else None
        ),

        organization=WorkspaceOrganization(
            public_id=organization.public_id,
            name=organization.name,
            description=organization.description,
            logo_url=organization.logo_url,
        ),

        organization_unit=serialize_unit(
            current_unit
        ),

        organization_units=[
            serialize_unit(unit)
            for unit in units
        ],

        assignee=(
            WorkspacePerson(
                public_id=task.assignee.public_id,
                full_name=task.assignee.full_name,
            )
            if task.assignee
            else None
        ),

        reviewer=(
            WorkspacePerson(
                public_id=task.reviewer.public_id,
                full_name=task.reviewer.full_name,
            )
            if task.reviewer
            else None
        ),
        approvers=[
            WorkspacePerson(public_id=user.public_id, full_name=user.full_name)
            for user in TaskService.approvers(db, access.tree, task)
        ],
        needs_approval=task.needs_approval,
        can_manage=access.can_manage(task.organization_unit_id),
        can_approve=can_approve_task(access, task, current_user),
        result=task.result,
        reviewer_feedback=task.reviewer_feedback,

        tools=[],
        activity=[
            {
                "public_id": activity.public_id,
                "organization_public_id": activity.organization_public_id,
                "user_public_id": activity.user_public_id,
                "action": activity.action,
                "target_type": activity.target_type,
                "target_public_id": activity.target_public_id,
                "description": activity.description or "",
                "created_at": activity.created_at,
            }
            for activity in ActivityLogRepository.get_by_task(
                db,
                organization.id,
                task.id,
            )
        ],
    )