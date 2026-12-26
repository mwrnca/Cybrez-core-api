from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session, joinedload

from app.models.enums import TaskStatus
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.services.notification_service import NotificationService


def queue_daily_task_reminders(
    db: Session,
    today: date | None = None,
) -> int:
    local_now = datetime.now().astimezone()
    reminder_date = today or local_now.date()
    local_start = datetime.combine(
        reminder_date,
        time.min,
        tzinfo=local_now.tzinfo,
    )
    next_day = local_start + timedelta(days=1)
    tasks = (
        db.query(Task)
        .join(Project, Task.project_id == Project.id)
        .join(User, User.id == Task.assignee_id)
        .join(
            Membership,
            (Membership.organization_id == Project.organization_id)
            & (Membership.user_id == User.public_id),
        )
        .filter(
            Task.due_date.is_not(None),
            Task.status != TaskStatus.done,
            Task.deleted_at.is_(None),
            Task.is_archived.is_(False),
            Task.due_date < next_day,
        )
        .options(joinedload(Task.assignee))
        .all()
    )

    created_count = 0
    for task in tasks:
        due_date = task.due_date
        if due_date.tzinfo is None:
            due_date = due_date.replace(tzinfo=local_now.tzinfo)
        else:
            due_date = due_date.astimezone(local_now.tzinfo)
        is_overdue = due_date < local_start
        notification_type = "task_overdue" if is_overdue else "task_due"
        reference_id = f"{task.public_id}:{reminder_date.isoformat()}"
        exists = (
            db.query(Notification.id)
            .filter(
                Notification.user_id == task.assignee_id,
                Notification.type == notification_type,
                Notification.reference_id == reference_id,
            )
            .first()
        )
        if exists is not None or task.assignee is None:
            continue

        notification = NotificationService.create(
            db,
            task.assignee,
            title="Overdue task" if is_overdue else "Task due today",
            message=(
                f"'{task.title}' is overdue."
                if is_overdue
                else f"'{task.title}' is due today."
            ),
            type=notification_type,
            reference_id=reference_id,
        )
        if notification is not None:
            created_count += 1

    return created_count
