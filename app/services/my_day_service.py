from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session, joinedload

from app.models.enums import TaskStatus
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.project import Project
from app.models.school_course import SchoolCourse
from app.models.school_schedule import SchoolSchedule
from app.models.task import Task
from app.models.user import User
from app.services.calendar_service import my_classes
from app.services.notification_service import NotificationService


class MyDayService:
    @staticmethod
    def get_for_user(db: Session, current_user: User) -> dict:
        local_now = datetime.now().astimezone()
        today = local_now.date()
        local_start = datetime.combine(today, time.min, tzinfo=local_now.tzinfo)
        next_day = local_start + timedelta(days=1)

        accessible_tasks = (
            db.query(Task)
            .join(Project, Task.project_id == Project.id)
            .join(
                Membership,
                Membership.organization_id == Project.organization_id,
            )
            .filter(
                Membership.user_id == current_user.public_id,
                Task.assignee_id == current_user.id,
                Task.deleted_at.is_(None),
                Task.is_archived.is_(False),
                Task.status != TaskStatus.done,
            )
            .options(joinedload(Task.project))
        )
        overdue_tasks = (
            accessible_tasks.filter(
                Task.due_date.is_not(None),
                Task.due_date < local_start,
            )
            .order_by(Task.due_date.asc())
            .all()
        )
        tasks_due_today = (
            accessible_tasks.filter(
                Task.due_date >= local_start,
                Task.due_date < next_day,
            )
            .order_by(Task.due_date.asc())
            .all()
        )

        classes_today = (
            db.query(SchoolSchedule)
            .join(
                SchoolCourse,
                SchoolSchedule.course_id == SchoolCourse.id,
            )
            .join(
                Organization,
                SchoolSchedule.organization_id == Organization.public_id,
            )
            .join(
                Membership,
                Membership.organization_id == Organization.public_id,
            )
            .filter(
                Membership.user_id == current_user.public_id,
                Organization.organization_type == "school",
                SchoolCourse.organization_id == SchoolSchedule.organization_id,
                my_classes(current_user, today),
                SchoolSchedule.weekday == today.weekday(),
            )
            .options(
                joinedload(SchoolSchedule.course).joinedload(
                    SchoolCourse.lecturer
                ),
                joinedload(SchoolSchedule.room),
            )
            .order_by(SchoolSchedule.start_time)
            .all()
        )

        unread_notifications = NotificationService.get_unread_for_user(
            db,
            current_user.id,
        )

        return {
            "today": today,
            "overdue_tasks": overdue_tasks,
            "tasks_due_today": tasks_due_today,
            "classes_today": classes_today,
            "unread_notifications": unread_notifications,
        }
