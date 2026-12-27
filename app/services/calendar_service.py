from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.core.organization_access import has_role
from app.core.roles import Roles
from app.models.enums import TaskStatus
from app.models.logistics import Delivery
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.project import Project
from app.models.school_assignment import SchoolAssignment
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.school_event import SchoolEvent
from app.models.school_schedule import SchoolSchedule
from app.models.school_student import SchoolTerm
from app.models.shared_core import OrganizationEvent
from app.models.task import Task
from app.models.user import User


def my_courses(user: User):
    """Courses the user teaches or is enrolled in."""
    return or_(
        SchoolCourse.lecturer_id == user.public_id,
        SchoolCourse.enrollments.any(
            SchoolCourseEnrollment.student_id == user.public_id
        ),
    )


def in_semester(day: date):
    """Classes without a semester are there all the time."""
    return or_(
        SchoolSchedule.term_id.is_(None),
        SchoolSchedule.term.has(
            and_(SchoolTerm.starts_on <= day, SchoolTerm.ends_on >= day)
        ),
    )


def my_classes(user: User, day: date | None = None):
    """Classes the user teaches, or takes in the semester they registered for."""
    mine = or_(
        SchoolCourse.lecturer_id == user.public_id,
        SchoolCourse.enrollments.any(
            and_(
                SchoolCourseEnrollment.student_id == user.public_id,
                or_(
                    SchoolSchedule.term_id.is_(None),
                    SchoolCourseEnrollment.term_id == SchoolSchedule.term_id,
                    # Joined before the school used semesters.
                    SchoolCourseEnrollment.term.has(SchoolTerm.starts_on.is_(None)),
                ),
            )
        ),
    )
    return mine if day is None else and_(mine, in_semester(day))


class CalendarService:
    @staticmethod
    def get_items(
        db: Session,
        user: User,
        start: date,
        end: date,
        organization_id: UUID | None = None,
    ) -> list[dict]:
        memberships = (
            db.query(Membership)
            .join(Organization, Membership.organization_id == Organization.public_id)
            .options(joinedload(Membership.organization))
            .filter(
                Membership.user_id == user.public_id,
                Organization.deleted_at.is_(None),
            )
        )
        if organization_id is not None:
            memberships = memberships.filter(
                Membership.organization_id == organization_id
            )
        memberships = memberships.all()
        organizations = {item.organization_id: item.organization for item in memberships}
        roles = {item.organization_id: item for item in memberships}

        # The server does not know the user's time zone. Send a day extra on
        # both sides, and let the calendar page put each item on its own day.
        first = datetime.combine(start, time.min, timezone.utc) - timedelta(days=1)
        last = datetime.combine(end, time.min, timezone.utc) + timedelta(days=2)

        def item(organization_id: UUID, **values) -> dict:
            return {
                "organization_id": organization_id,
                "organization_name": organizations[organization_id].name,
                **values,
            }

        items = []
        for event in db.query(OrganizationEvent).filter(
            OrganizationEvent.organization_id.in_(organizations),
            OrganizationEvent.starts_at >= first,
            OrganizationEvent.starts_at < last,
        ):
            items.append(
                item(
                    event.organization_id,
                    kind="event",
                    public_id=event.public_id,
                    title=event.title,
                    detail=event.place,
                    url="/calendar",
                    starts_at=event.starts_at,
                    ends_at=event.ends_at,
                    can_edit=has_role(roles[event.organization_id], Roles.MANAGER),
                )
            )

        staff_in = [
            key for key, membership in roles.items() if has_role(membership, Roles.VIEWER)
        ]
        for task in (
            db.query(Task)
            .join(Project, Task.project_id == Project.id)
            .options(joinedload(Task.project))
            .filter(
                Project.organization_id.in_(staff_in),
                Project.deleted_at.is_(None),
                Task.assignee_id == user.id,
                Task.deleted_at.is_(None),
                Task.is_archived.is_(False),
                Task.status != TaskStatus.done,
                Task.due_date >= first,
                Task.due_date < last,
            )
        ):
            items.append(
                item(
                    task.project.organization_id,
                    kind="task",
                    public_id=task.public_id,
                    title=task.title,
                    detail=task.project.name,
                    url=f"/tasks/{task.public_id}",
                    starts_at=task.due_date,
                )
            )

        for delivery in db.query(Delivery).filter(
            Delivery.organization_id.in_(staff_in),
            Delivery.driver_id == user.public_id,
            Delivery.status.in_(["assigned", "picked_up", "in_transit"]),
            Delivery.scheduled_start >= first,
            Delivery.scheduled_start < last,
        ):
            items.append(
                item(
                    delivery.organization_id,
                    kind="delivery",
                    public_id=delivery.public_id,
                    title=delivery.title,
                    detail=delivery.dropoff_address,
                    url=f"/organizations/{delivery.organization_id}/logistics",
                    starts_at=delivery.scheduled_start,
                    ends_at=delivery.scheduled_end,
                )
            )

        schools = [
            key
            for key, organization in organizations.items()
            if organization.organization_type == "school"
        ]
        if schools:
            items += CalendarService._school_items(
                db, user, start, end, first, last, schools, item
            )
        return items

    @staticmethod
    def _school_items(db, user, start, end, first, last, schools, item) -> list[dict]:
        items = []
        for event in db.query(SchoolEvent).filter(
            SchoolEvent.organization_id.in_(schools),
            SchoolEvent.event_date.between(start, end),
        ):
            items.append(
                item(
                    event.organization_id,
                    kind="event",
                    public_id=event.public_id,
                    title=event.title,
                    detail=event.place,
                    url=f"/organizations/{event.organization_id}/school",
                    local_date=event.event_date,
                    local_start=event.event_time,
                )
            )

        for assignment in (
            db.query(SchoolAssignment)
            .join(SchoolCourse, SchoolAssignment.course_id == SchoolCourse.id)
            .options(joinedload(SchoolAssignment.course))
            .filter(
                SchoolAssignment.organization_id.in_(schools),
                SchoolAssignment.due_at >= first,
                SchoolAssignment.due_at < last,
                my_courses(user),
            )
        ):
            items.append(
                item(
                    assignment.organization_id,
                    kind="deadline",
                    public_id=assignment.public_id,
                    title=assignment.title,
                    detail=assignment.course.name,
                    url=f"/organizations/{assignment.organization_id}/school",
                    starts_at=assignment.due_at,
                )
            )

        classes = (
            db.query(SchoolSchedule)
            .join(SchoolCourse, SchoolSchedule.course_id == SchoolCourse.id)
            .options(
                joinedload(SchoolSchedule.course), joinedload(SchoolSchedule.room)
            )
            .filter(SchoolSchedule.organization_id.in_(schools), my_classes(user))
            .all()
        )
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            for schedule in classes:
                term = schedule.term
                in_term = term is None or term.starts_on <= day <= term.ends_on
                if schedule.weekday == day.weekday() and in_term:
                    items.append(
                        item(
                            schedule.organization_id,
                            kind="class",
                            public_id=schedule.public_id,
                            title=schedule.course_name,
                            detail=schedule.room_name,
                            url=f"/organizations/{schedule.organization_id}/school",
                            local_date=day,
                            local_start=schedule.start_time,
                            local_end=schedule.end_time,
                        )
                    )
        return items
