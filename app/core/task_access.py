"""Who may see and change a task. Every page that shows tasks uses this.

* Managers and higher see every task in the organization.
* A head or deputy sees the tasks of their part of the organization.
* Everyone else sees the tasks they do, approve or created themselves.
"""
from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.roles import Roles
from app.core.unit_access import UnitAccess, managed_unit_ids
from app.models.comment import Comment
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.project import Project
from app.models.task import Task
from app.models.user import User


def _organizations(user: User, minimum_role: str):
    roles = [
        role
        for role, level in ROLE_HIERARCHY.items()
        if level >= ROLE_HIERARCHY[minimum_role]
    ]
    return (
        select(Membership.organization_id)
        .join(Organization, Organization.public_id == Membership.organization_id)
        .where(
            Membership.user_id == user.public_id,
            Membership.role.in_(roles),
            Organization.deleted_at.is_(None),
        )
    )


def visible_tasks(db: Session, user: User):
    """A filter for a query that already joins Task and Project."""
    return or_(
        Project.organization_id.in_(_organizations(user, Roles.MANAGER)),
        and_(
            Project.organization_id.in_(_organizations(user, Roles.VIEWER)),
            or_(
                Task.assignee_id == user.id,
                Task.reviewer_id == user.id,
                Task.created_by_id == user.id,
                Task.organization_unit_id.in_(managed_unit_ids(db, user)),
            ),
        ),
    )


def can_view_task(access: UnitAccess, task: Task, user: User) -> bool:
    if access.role is None or access.role == Roles.STUDENT:
        return False
    return access.can_manage(task.organization_unit_id) or user.id in (
        task.assignee_id,
        task.reviewer_id,
        task.created_by_id,
    )


def can_approve_task(access: UnitAccess, task: Task, user: User) -> bool:
    """The chosen approver, or else the head of the department (or higher)."""
    if access.role is None or task.assignee is None or task.assignee_id == user.id:
        return False
    tree, unit_id, person = access.tree, task.organization_unit_id, task.assignee.public_id
    if task.reviewer is not None and (
        unit_id is None or tree.can_approve(task.reviewer.public_id, unit_id, person)
    ):
        return task.reviewer_id == user.id
    return tree.can_approve(user.public_id, unit_id, person)


def require_task_view(db: Session, task: Task, user: User) -> UnitAccess:
    """Stop here if the user may not open this task.

    It says "not found", so nobody learns that the task exists.
    """
    access = UnitAccess(db, task.project.organization_id, user)
    if not can_view_task(access, task, user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Task not found."
        )
    return access


def require_comment_view(db: Session, task: Task, user: User) -> None:
    """A department's comments are as private as its tasks.

    Tasks without a department keep the older rule: all staff may read them.
    """
    if task.organization_unit_id is not None:
        require_task_view(db, task, user)


def visible_comments(db: Session, user: User):
    """The same rule for a query that joins Comment, Task and Project."""
    return and_(
        Project.organization_id.in_(_organizations(user, Roles.EMPLOYEE)),
        or_(Task.organization_unit_id.is_(None), visible_tasks(db, user)),
    )


def without_private_tasks(db: Session, user: User, logs: list) -> list:
    """Leave out history about tasks of departments this person cannot see."""
    comments = {log.target_id for log in logs if log.target_type == "comment"}
    task_of_comment = dict(
        db.query(Comment.id, Comment.task_id).filter(Comment.id.in_(comments)).all()
    )

    def task_id(log) -> int | None:
        if log.target_type == "task":
            return log.target_id
        if log.target_type == "comment":
            return task_of_comment.get(log.target_id)
        return None

    ids = {task_id(log) for log in logs} - {None}
    private = (
        db.query(Task.id)
        .join(Project, Task.project_id == Project.id)
        .filter(Task.id.in_(ids), Task.organization_unit_id.is_not(None))
    )
    # Not "NOT visible": in a database, NOT of an empty value is still empty.
    hidden = {id_ for (id_,) in private}
    hidden -= {id_ for (id_,) in private.filter(visible_tasks(db, user))}
    return [log for log in logs if task_id(log) not in hidden]
