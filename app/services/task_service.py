from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization_unit import OrganizationUnit
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.models.enums import TaskStatus

from app.repositories.membership_repository import MembershipRepository
from app.repositories.task_repository import TaskRepository

from app.schemas.task import TaskCreate, TaskUpdate
from app.services.activity_log_service import ActivityLogService
from app.services.notification_service import NotificationService


class TaskService:

    @staticmethod
    def _ensure_project_open(project: Project) -> None:
        if project.is_completed:
            raise ValueError("Tasks in a completed project cannot be changed")

    @staticmethod
    def _resolve_assignee(
        db: Session,
        user_public_id: UUID | None,
        organization_id: UUID,
        role_label: str = "Assignee",
    ) -> int | None:

        if user_public_id is None:
            return None

        user = (
            db.query(User)
            .filter(User.public_id == user_public_id)
            .first()
        )

        if user is None:
            raise ValueError(f"{role_label} not found")

        membership = (
            MembershipRepository.get_by_user_and_organization(
                db,
                user.public_id,
                organization_id,
            )
        )

        if membership is None:
            raise ValueError(
                f"{role_label} is not a member of this organization"
            )

        return user.id

    @staticmethod
    def _resolve_organization_unit(
        db: Session,
        unit_public_id: UUID | None,
        organization_id: UUID,
    ) -> int | None:

        if unit_public_id is None:
            return None

        unit = (
            db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.public_id == unit_public_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .first()
        )

        if unit is None:
            raise ValueError("Organization unit not found")

        if unit.organization_id != organization_id:
            raise ValueError(
                "Organization unit does not belong to this organization"
            )

        return unit.id

    @staticmethod
    def create(
        db: Session,
        project: Project,
        current_user: User,
        data: TaskCreate,
    ):
        TaskService._ensure_project_open(project)

        assignee_id = TaskService._resolve_assignee(
            db,
            data.assignee_id,
            project.organization_id,
        )
        reviewer_id = TaskService._resolve_assignee(
            db,
            data.reviewer_id,
            project.organization_id,
            "Reviewer",
        )

        organization_unit_id = (
            TaskService._resolve_organization_unit(
                db,
                data.organization_unit_id,
                project.organization_id,
            )
        )

        task = Task(
            project_id=project.id,
            title=data.title,
            description=data.description,
            status=data.status,
            priority=data.priority,
            assignee_id=assignee_id,
            reviewer_id=reviewer_id,
            organization_unit_id=organization_unit_id,
            due_date=data.due_date,
        )

        task = TaskRepository.create(
            db,
            task,
        )

        ActivityLogService.log(
            db=db,
            organization_id=project.organization.id,
            user_id=current_user.id,
            action="task_created",
            target_type="task",
            target_id=task.id,
            description=f"Created task '{task.title}'",
        )

        if task.assignee_id is not None:
            assignee = db.query(User).filter(User.id == task.assignee_id).first()
            if assignee is not None:
                NotificationService.create(
                    db,
                    assignee,
                    title="Task assigned to you",
                    message=f"You were assigned '{task.title}'.",
                    type="task_assignment",
                    reference_id=str(task.public_id),
                )

        return task

    @staticmethod
    def get_all(
        db: Session,
        project_id: int,
    ):
        return TaskRepository.get_by_project(
            db,
            project_id,
        )

    @staticmethod
    def update(
        db: Session,
        task: Task,
        current_user: User,
        data: TaskUpdate,
    ):
        TaskService._ensure_project_open(task.project)
        previous_assignee_id = task.assignee_id

        assignee_id = TaskService._resolve_assignee(
            db,
            data.assignee_id,
            task.project.organization_id,
        )

        organization_unit_id = (
            TaskService._resolve_organization_unit(
                db,
                data.organization_unit_id,
                task.project.organization_id,
            )
        )

        task.title = data.title
        task.description = data.description
        task.status = data.status
        task.priority = data.priority
        task.assignee_id = assignee_id
        task.organization_unit_id = organization_unit_id
        task.due_date = data.due_date

        task = TaskRepository.update(
            db,
            task,
        )

        ActivityLogService.log(
            db=db,
            organization_id=task.project.organization.id,
            user_id=current_user.id,
            action="task_updated",
            target_type="task",
            target_id=task.id,
            description=f"Updated task '{task.title}'",
        )

        if task.assignee_id is not None and task.assignee_id != previous_assignee_id:
            assignee = db.query(User).filter(User.id == task.assignee_id).first()
            if assignee is not None:
                NotificationService.create(
                    db,
                    assignee,
                    title="Task assigned to you",
                    message=f"You were assigned '{task.title}'.",
                    type="task_assignment",
                    reference_id=str(task.public_id),
                )

        return task

    @staticmethod
    def delete(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)

        task = TaskRepository.delete(
            db,
            task,
            current_user.id,
        )

        ActivityLogService.log(
            db=db,
            organization_id=task.project.organization.id,
            user_id=current_user.id,
            action="task_deleted",
            target_type="task",
            target_id=task.id,
            description=f"Deleted task '{task.title}'",
        )

        return task

    @staticmethod
    def restore(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)

        if task.deleted_at is None:
            raise ValueError("Task is not deleted")

        task = TaskRepository.restore(
            db,
            task,
        )

        ActivityLogService.log(
            db=db,
            organization_id=task.project.organization.id,
            user_id=current_user.id,
            action="task_restored",
            target_type="task",
            target_id=task.id,
            description=f"Restored task '{task.title}'",
        )

        return task

    @staticmethod
    def archive(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)

        if task.is_archived:
            raise ValueError("Task is already archived")

        task = TaskRepository.archive(
            db,
            task,
        )

        ActivityLogService.log(
            db=db,
            organization_id=task.project.organization.id,
            user_id=current_user.id,
            action="task_archived",
            target_type="task",
            target_id=task.id,
            description=f"Archived task '{task.title}'",
        )

        return task

    @staticmethod
    def unarchive(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)

        if not task.is_archived:
            raise ValueError("Task is not archived")

        task = TaskRepository.unarchive(
            db,
            task,
        )

        ActivityLogService.log(
            db=db,
            organization_id=task.project.organization.id,
            user_id=current_user.id,
            action="task_unarchived",
            target_type="task",
            target_id=task.id,
            description=f"Unarchived task '{task.title}'",
        )

        return task

    @staticmethod
    def submit_result(
        db: Session,
        task: Task,
        current_user: User,
        result: str,
    ):
        TaskService._ensure_project_open(task.project)

        if task.assignee_id != current_user.id:
            raise ValueError("Only the assignee can submit this task")

        if task.status == TaskStatus.done:
            raise ValueError("Completed tasks cannot be submitted")

        task.status = TaskStatus.review

        return TaskRepository.submit_result(
            db,
            task,
            result,
            datetime.now(timezone.utc),
        )

    @staticmethod
    def approve_review(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)

        if task.reviewer_id != current_user.id:
            raise ValueError("Only the assigned reviewer can approve this task")

        if task.status != TaskStatus.review:
            raise ValueError("Task is not awaiting review")

        task.status = TaskStatus.done

        return TaskRepository.approve_review(
            db,
            task,
            datetime.now(timezone.utc),
        )

    @staticmethod
    def return_for_changes(
        db: Session,
        task: Task,
        current_user: User,
        feedback: str,
    ):
        TaskService._ensure_project_open(task.project)

        if task.reviewer_id != current_user.id:
            raise ValueError("Only the assigned reviewer can return this task")

        if task.status != TaskStatus.review:
            raise ValueError("Task is not awaiting review")

        task.status = TaskStatus.in_progress

        return TaskRepository.return_for_changes(
            db,
            task,
            feedback,
            datetime.now(timezone.utc),
        )