from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.project import Project
from app.models.task import Task
from app.models.user import User

from app.repositories.project_repository import ProjectRepository
from app.schemas.project import (
    ProjectCompleteRequest,
    ProjectCreate,
    ProjectUpdate,
)
from app.services.activity_log_service import ActivityLogService


class ProjectService:

    @staticmethod
    def complete(
        db: Session,
        project: Project,
        current_user: User,
        data: ProjectCompleteRequest,
    ):
        if project.is_completed:
            raise ValueError("Project is already completed")

        task_ids = [entry.task_public_id for entry in data.workspaces]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Workspace snapshots contain duplicate tasks")

        if task_ids:
            matching_tasks = (
                db.query(Task.public_id)
                .filter(
                    Task.project_id == project.id,
                    Task.public_id.in_(task_ids),
                    Task.deleted_at.is_(None),
                )
                .all()
            )
            if len(matching_tasks) != len(task_ids):
                raise ValueError("A workspace task does not belong to this project")

        project.workspace_snapshot = {
            str(entry.task_public_id): entry.blocks
            for entry in data.workspaces
        }
        project.is_completed = True
        project.completed_at = datetime.now(timezone.utc)
        project.completed_by_user_id = current_user.public_id

        db.add(project)
        db.commit()
        db.refresh(project)

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="project_completed",
            target_type="project",
            target_id=project.id,
            description=f"Completed project '{project.name}'",
        )

        return project

    @staticmethod
    def create(
        db: Session,
        organization: Organization,
        current_user: User,
        data: ProjectCreate,
        unit: OrganizationUnit | None = None,
    ):
        project = Project(
            organization_id=organization.public_id,
            organization_unit_id=unit.id if unit else None,
            name=data.name,
            description=data.description,
        )

        project = ProjectRepository.create(
            db,
            project,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="project_created",
            target_type="project",
            target_id=project.id,
            description=f"Created project '{project.name}'",
        )

        return project

    @staticmethod
    def get_all(
        db: Session,
        organization_public_id: UUID,
    ):
        return ProjectRepository.get_by_organization_public_id(
            db,
            organization_public_id,
        )

    @staticmethod
    def update(
        db: Session,
        project: Project,
        current_user: User,
        data: ProjectUpdate,
    ):
        if data.name is not None:
            project.name = data.name

        if data.description is not None:
            project.description = data.description

        project = ProjectRepository.update(
            db,
            project,
        )

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="project_updated",
            target_type="project",
            target_id=project.id,
            description=f"Updated project '{project.name}'",
        )

        return project

    @staticmethod
    def delete(
        db: Session,
        project: Project,
        current_user: User,
    ):
        organization_int_id = project.organization.id

        ProjectRepository.delete(
            db,
            project,
            current_user.id,
        )

        ActivityLogService.log(
            db=db,
            organization_id=organization_int_id,
            user_id=current_user.id,
            action="project_deleted",
            target_type="project",
            target_id=project.id,
            description=f"Deleted project '{project.name}'",
        )

    @staticmethod
    def restore(
        db: Session,
        project: Project,
        current_user: User,
    ):
        if project.deleted_at is None:
            raise ValueError("Project is not deleted")

        project = ProjectRepository.restore(
            db,
            project,
        )

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="project_restored",
            target_type="project",
            target_id=project.id,
            description=f"Restored project '{project.name}'",
        )

        return project

    @staticmethod
    def archive(
        db: Session,
        project: Project,
        current_user: User,
    ):
        if project.is_archived:
            raise ValueError("Project is already archived")

        project = ProjectRepository.archive(
            db,
            project,
        )

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="project_archived",
            target_type="project",
            target_id=project.id,
            description=f"Archived project '{project.name}'",
        )

        return project

    @staticmethod
    def unarchive(
        db: Session,
        project: Project,
        current_user: User,
    ):
        if not project.is_archived:
            raise ValueError("Project is not archived")

        project = ProjectRepository.unarchive(
            db,
            project,
        )

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="project_unarchived",
            target_type="project",
            target_id=project.id,
            description=f"Unarchived project '{project.name}'",
        )

        return project