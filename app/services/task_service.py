from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.task_access import can_approve_task
from app.core.unit_access import UnitAccess, UnitTree
from app.models.activity_log import ActivityLog
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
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
    def _check_place(
        db: Session,
        access: UnitAccess,
        unit_id: int | None,
        data: TaskCreate | TaskUpdate,
        assignee_id: int | None,
        reviewer_id: int | None,
    ) -> None:
        """May this person put the task there, and give it to that person?"""
        people = {
            user.id: user.public_id
            for user in db.query(User).filter(User.id.in_([assignee_id, reviewer_id]))
        }
        assignee, reviewer = people.get(assignee_id), people.get(reviewer_id)
        if not access.org_wide:
            if unit_id is None:
                raise PermissionError("Choose a department for this task.")
            if not access.can_manage(unit_id):
                # Sent to another department. Its head decides who does it.
                if assignee or reviewer or data.status != TaskStatus.todo:
                    raise PermissionError(
                        "The head of that department chooses who does this. "
                        "Leave the person empty and the status on 'to do'."
                    )
                return
            if assignee and not TaskService._works_in(db, assignee, access.managed):
                raise PermissionError(
                    "You can only give work to people in the departments you lead."
                )
        if (
            unit_id is not None
            and reviewer
            and not access.tree.can_approve(reviewer, unit_id, assignee or UUID(int=0))
        ):
            raise ValueError(
                "This person cannot approve this task. Choose someone above the "
                "person who does it, or leave it empty."
            )

    @staticmethod
    def _works_in(db: Session, user_id: UUID, unit_ids: set[int]) -> bool:
        return (
            db.query(OrganizationUnitMembership.id)
            .filter(
                OrganizationUnitMembership.user_id == user_id,
                OrganizationUnitMembership.organization_unit_id.in_(unit_ids),
            )
            .first()
            is not None
        )

    @staticmethod
    def _log(db: Session, task: Task, user: User | None, action: str, text: str):
        """One line of history, in the same save as the change itself."""
        db.add(
            ActivityLog(
                organization_id=task.project.organization.id,
                user_id=user.id if user else None,
                action=action,
                target_type="task",
                target_id=task.id,
                description=text,
            )
        )

    @staticmethod
    def _notify(db: Session, task: Task, users, title: str, message: str, type: str):
        for user in users:
            NotificationService.create(
                db,
                user,
                title=title,
                message=message,
                type=type,
                reference_id=str(task.public_id),
            )

    @staticmethod
    def approvers(db: Session, tree: UnitTree, task: Task) -> list[User]:
        """The people who should approve this task now."""
        if task.assignee is None:
            return []
        person = task.assignee.public_id
        if task.reviewer is not None and (
            task.organization_unit_id is None
            or tree.can_approve(
                task.reviewer.public_id, task.organization_unit_id, person
            )
        ):
            return [task.reviewer]
        return (
            db.query(User)
            .filter(User.public_id.in_(tree.approvers(task.organization_unit_id, person)))
            .order_by(User.full_name)
            .all()
        )

    @staticmethod
    def _announce_place(
        db: Session, access: UnitAccess, task: Task, actor: User, previous_assignee
    ) -> None:
        """Tell the person who got the task, or the head who must hand it out."""
        if task.assignee is not None:
            if task.assignee_id != previous_assignee:
                TaskService._notify(
                    db, task, [task.assignee], "Task assigned to you",
                    f"You were assigned '{task.title}'.", "task_assignment",
                )
        elif task.organization_unit_id and not access.can_manage(
            task.organization_unit_id
        ):
            heads = access.tree.approvers(task.organization_unit_id, actor.public_id)
            TaskService._notify(
                db, task,
                db.query(User).filter(User.public_id.in_(heads)).all(),
                "Work for your department",
                f"{actor.full_name} sent '{task.title}' to "
                f"{task.organization_unit.name}. Choose who does it.",
                "task_to_allocate",
            )

    @staticmethod
    def create(
        db: Session,
        project: Project,
        current_user: User,
        data: TaskCreate,
    ):
        TaskService._ensure_project_open(project)
        access = UnitAccess(db, project.organization_id, current_user)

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
        TaskService._check_place(
            db, access, organization_unit_id, data, assignee_id, reviewer_id
        )
        needs_approval = data.needs_approval
        if needs_approval is None:
            # Writing down work that is already done needs no approval.
            needs_approval = data.status != TaskStatus.done and (
                organization_unit_id is not None or reviewer_id is not None
            )
        elif needs_approval and data.status in (TaskStatus.done, TaskStatus.review):
            raise ValueError("A new task that needs approval cannot be finished yet.")

        task = Task(
            project_id=project.id,
            title=data.title,
            description=data.description,
            status=data.status,
            priority=data.priority,
            assignee_id=assignee_id,
            reviewer_id=reviewer_id,
            organization_unit_id=organization_unit_id,
            created_by_id=current_user.id,
            needs_approval=needs_approval,
            due_date=data.due_date,
        )
        task.project = project
        db.add(task)
        db.flush()
        TaskService._log(
            db, task, current_user, "task_created", f"Created task '{task.title}'"
        )
        if task.assignee is not None:
            TaskService._log(
                db, task, current_user, "task_assigned",
                f"Gave '{task.title}' to {task.assignee.full_name}",
            )
        db.commit()
        db.refresh(task)

        TaskService._announce_place(db, access, task, current_user, None)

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
        db.refresh(task, with_for_update=True)
        access = UnitAccess(db, task.project.organization_id, current_user)
        previous_assignee_id = task.assignee_id
        previous_unit_id = task.organization_unit_id

        assignee_id = TaskService._resolve_assignee(
            db,
            data.assignee_id,
            task.project.organization_id,
        )
        reviewer_id = task.reviewer_id
        if "reviewer_id" in data.model_fields_set:
            reviewer_id = TaskService._resolve_assignee(
                db, data.reviewer_id, task.project.organization_id, "Reviewer"
            )
        organization_unit_id = (
            TaskService._resolve_organization_unit(
                db,
                data.organization_unit_id,
                task.project.organization_id,
            )
        )
        moved = organization_unit_id != previous_unit_id
        if moved and "reviewer_id" not in data.model_fields_set:
            reviewer_id = None  # The approver of the old department.
        if (
            moved
            or assignee_id != previous_assignee_id
            or reviewer_id != task.reviewer_id
        ):
            TaskService._check_place(
                db, access, organization_unit_id, data, assignee_id, reviewer_id
            )

        needs_approval = task.needs_approval
        if data.needs_approval is not None:
            needs_approval = data.needs_approval
        elif moved and organization_unit_id is not None:
            needs_approval = True
        if (
            task.needs_approval
            and task.assignee_id == current_user.id
            and not (needs_approval and reviewer_id == task.reviewer_id)
        ):
            raise PermissionError("You cannot change who approves your own work.")
        if (
            (needs_approval or task.needs_approval)
            and data.status in (TaskStatus.done, TaskStatus.review)
            and data.status != task.status
        ):
            raise ValueError(
                "This task needs approval. The person who does it submits it, "
                "and then it can be approved."
            )

        task.title = data.title
        task.description = data.description
        task.status = data.status
        task.priority = data.priority
        task.assignee_id = assignee_id
        task.reviewer_id = reviewer_id
        task.needs_approval = needs_approval
        task.organization_unit_id = organization_unit_id
        task.due_date = data.due_date
        if (
            task.status == TaskStatus.review
            and assignee_id != previous_assignee_id
            and task.submitted_at is not None
        ):
            # The new person has not handed in anything yet.
            task.status = TaskStatus.todo
        db.flush()
        db.expire(task, ["assignee", "reviewer", "organization_unit"])

        TaskService._log(
            db, task, current_user, "task_updated", f"Updated task '{task.title}'"
        )
        if moved:
            where = task.organization_unit.name if task.organization_unit else "no department"
            TaskService._log(
                db, task, current_user, "task_moved", f"Moved '{task.title}' to {where}"
            )
        if assignee_id != previous_assignee_id:
            who = task.assignee.full_name if task.assignee else "nobody yet"
            TaskService._log(
                db, task, current_user, "task_assigned", f"Gave '{task.title}' to {who}"
            )
        db.commit()
        db.refresh(task)

        if moved or assignee_id != previous_assignee_id:
            TaskService._announce_place(
                db, access, task, current_user, previous_assignee_id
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
    def start(db: Session, task: Task, current_user: User):
        TaskService._ensure_project_open(task.project)
        db.refresh(task, with_for_update=True)
        if task.assignee_id != current_user.id:
            raise ValueError("Only the assignee can start this task")
        if task.status not in (TaskStatus.todo, TaskStatus.blocked):
            raise ValueError("This task has already started")
        task.status = TaskStatus.in_progress
        TaskService._log(
            db, task, current_user, "task_started", f"Started '{task.title}'"
        )
        return TaskRepository.update(db, task)

    @staticmethod
    def submit_result(
        db: Session,
        task: Task,
        current_user: User,
        result: str,
    ):
        TaskService._ensure_project_open(task.project)
        db.refresh(task, with_for_update=True)

        if task.assignee_id != current_user.id:
            raise ValueError("Only the assignee can submit this task")

        if task.status == TaskStatus.done:
            raise ValueError("Completed tasks cannot be submitted")

        tree = UnitTree(db, task.project.organization_id)
        approvers = TaskService.approvers(db, tree, task)
        # Without a department everything is checked, as before. The owner of
        # an organization without admins has nobody above them.
        checked = task.needs_approval or task.organization_unit_id is None
        finished = not checked or not approvers
        task.status = TaskStatus.done if finished else TaskStatus.review
        TaskService._log(
            db, task, current_user,
            "task_finished" if finished else "task_submitted",
            f"Finished '{task.title}'" if finished
            else f"Submitted '{task.title}' for approval",
        )

        task = TaskRepository.submit_result(
            db,
            task,
            result,
            datetime.now(timezone.utc),
        )
        if not finished:
            TaskService._notify(
                db, task, approvers, "Waiting for your approval",
                f"{current_user.full_name} submitted '{task.title}'.",
                "task_review",
            )
        return task

    @staticmethod
    def _check_approver(db: Session, task: Task, user: User, what: str) -> None:
        db.refresh(task, with_for_update=True)
        access = UnitAccess(db, task.project.organization_id, user)
        if not can_approve_task(access, task, user):
            raise ValueError(f"Only the assigned reviewer can {what} this task")
        if task.status != TaskStatus.review:
            raise ValueError("Task is not awaiting review")

    @staticmethod
    def approve_review(
        db: Session,
        task: Task,
        current_user: User,
    ):
        TaskService._ensure_project_open(task.project)
        TaskService._check_approver(db, task, current_user, "approve")

        task.status = TaskStatus.done
        TaskService._log(
            db, task, current_user, "task_approved", f"Approved '{task.title}'"
        )

        task = TaskRepository.approve_review(
            db,
            task,
            datetime.now(timezone.utc),
        )
        TaskService._notify(
            db, task, [task.assignee], "Task approved",
            f"{current_user.full_name} approved '{task.title}'.", "task_reviewed",
        )
        return task

    @staticmethod
    def return_for_changes(
        db: Session,
        task: Task,
        current_user: User,
        feedback: str,
    ):
        TaskService._ensure_project_open(task.project)
        TaskService._check_approver(db, task, current_user, "return")

        task.status = TaskStatus.in_progress
        TaskService._log(
            db, task, current_user, "task_returned",
            f"Returned '{task.title}': {feedback[:300]}",
        )

        task = TaskRepository.return_for_changes(
            db,
            task,
            feedback,
            datetime.now(timezone.utc),
        )
        TaskService._notify(
            db, task, [task.assignee], "Task returned",
            f"{current_user.full_name} returned '{task.title}': {feedback[:300]}",
            "task_reviewed",
        )
        return task

    @staticmethod
    def open_work(db: Session, organization_id: UUID, user: User) -> list[Task]:
        return (
            db.query(Task)
            .join(Project, Task.project_id == Project.id)
            .filter(
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
                Task.assignee_id == user.id,
                Task.deleted_at.is_(None),
                Task.is_archived.is_(False),
                Task.status != TaskStatus.done,
            )
            .order_by(Task.due_date.asc().nullslast(), Task.id)
            .all()
        )

    @staticmethod
    def hand_back_work(db: Session, organization_id: UUID, user: User) -> list[Task]:
        """Someone leaves: their open tasks wait for a new person.

        The caller saves (commits) and then tells the heads.
        """
        tasks = TaskService.open_work(db, organization_id, user)
        for task in tasks:
            task.assignee_id = None
            task.status = TaskStatus.todo
            TaskService._log(
                db, task, None, "task_assigned",
                f"'{task.title}' needs a new person, because {user.full_name} left",
            )
        db.query(Task).filter(
            Task.reviewer_id == user.id,
            Task.status != TaskStatus.done,
            Task.project_id.in_(
                db.query(Project.id).filter(Project.organization_id == organization_id)
            ),
        ).update({"reviewer_id": None}, synchronize_session=False)
        return tasks

    @staticmethod
    def tell_heads_about(
        db: Session, organization_id: UUID, tasks: list[Task], user: User
    ) -> None:
        tree = UnitTree(db, organization_id)
        waiting: dict[UUID, int] = {}
        for task in tasks:
            for head in tree.approvers(task.organization_unit_id, user.public_id):
                waiting[head] = waiting.get(head, 0) + 1
        for head in db.query(User).filter(User.public_id.in_(waiting)):
            count = waiting[head.public_id]
            NotificationService.create(
                db,
                head,
                title="Work needs a new person",
                message=(
                    f"{user.full_name} left. {count} open "
                    f"{'task needs' if count == 1 else 'tasks need'} someone else."
                ),
                type="task_to_allocate",
                reference_id=str(organization_id),
            )
