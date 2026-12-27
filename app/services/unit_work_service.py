"""The "My department" page: what the head of a department must look at."""
from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.task_access import can_approve_task
from app.core.unit_access import UnitAccess
from app.models.enums import TaskStatus
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.project import Project
from app.models.task import Task
from app.models.user import User


def work_item(task: Task) -> dict:
    return {
        "public_id": task.public_id,
        "title": task.title,
        "project_name": task.project.name,
        "unit_name": task.organization_unit.name if task.organization_unit else None,
        "assignee_name": task.assignee.full_name if task.assignee else None,
        "status": task.status.value,
        "priority": task.priority.value,
        "due_date": task.due_date,
        "submitted_at": task.submitted_at,
    }


class UnitWorkService:
    @staticmethod
    def get(db: Session, access: UnitAccess, unit_ids: set[int], user: User) -> dict:
        now = datetime.now().astimezone()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        open_tasks = (
            db.query(Task)
            .join(Project, Task.project_id == Project.id)
            .options(
                joinedload(Task.project),
                joinedload(Task.assignee),
                joinedload(Task.reviewer),
                joinedload(Task.organization_unit),
            )
            .filter(
                Project.organization_id == access.tree.organization_id,
                Project.deleted_at.is_(None),
                Project.is_completed.is_(False),
                Task.deleted_at.is_(None),
                Task.is_archived.is_(False),
                Task.status != TaskStatus.done,
                or_(
                    Task.organization_unit_id.in_(unit_ids),
                    # Chosen as the approver, also outside the department.
                    Task.reviewer_id == user.id,
                ),
            )
            .order_by(Task.due_date.asc().nullslast(), Task.id)
            .all()
        )
        inside = [task for task in open_tasks if task.organization_unit_id in unit_ids]

        def is_late(task: Task) -> bool:
            return task.due_date is not None and task.due_date < today

        people = {}
        for placed in (
            db.query(OrganizationUnitMembership)
            .options(joinedload(OrganizationUnitMembership.user))
            .filter(OrganizationUnitMembership.organization_unit_id.in_(unit_ids))
            .order_by(OrganizationUnitMembership.is_main.desc())
        ):
            # Students are not staff, so they have no work here.
            if access.tree.roles.get(placed.user_id) not in (None, "student"):
                people.setdefault(
                    placed.user.id,
                    {
                        "user_id": placed.user_id,
                        "full_name": placed.user.full_name,
                        "job_title": placed.job_title,
                        "open_tasks": 0,
                        "late_tasks": 0,
                    },
                )
        for task in inside:
            person = people.get(task.assignee_id)
            if person is not None:
                person["open_tasks"] += 1
                person["late_tasks"] += is_late(task)

        return {
            "to_approve": [
                work_item(task)
                for task in open_tasks
                if task.status == TaskStatus.review
                and can_approve_task(access, task, user)
            ],
            "to_allocate": [
                work_item(task) for task in inside if task.assignee_id is None
            ],
            "late": [work_item(task) for task in inside if is_late(task)],
            "people": sorted(
                people.values(), key=lambda p: (-p["open_tasks"], p["full_name"])
            ),
        }
