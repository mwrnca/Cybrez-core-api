from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.roles import Roles
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.school_assignment import SchoolAssignment, SchoolSubmission
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.user import User
from app.services.notification_service import NotificationService


def queue_daily_school_assignment_reminders(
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
    start_utc = local_start.astimezone(timezone.utc)
    next_day_utc = next_day.astimezone(timezone.utc)
    assignments = db.query(SchoolAssignment).all()

    created_count = 0
    for assignment in assignments:
        due_at = assignment.due_at
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=timezone.utc)
        else:
            due_at = due_at.astimezone(timezone.utc)
        if not start_utc <= due_at < next_day_utc:
            continue
        students = (
            db.query(User)
            .join(
                SchoolCourseEnrollment,
                SchoolCourseEnrollment.student_id == User.public_id,
            )
            .join(
                Membership,
                (Membership.user_id == User.public_id)
                & (
                    Membership.organization_id
                    == assignment.organization_id
                ),
            )
            .filter(
                SchoolCourseEnrollment.course_id == assignment.course_id,
                Membership.role == Roles.STUDENT,
            )
            .all()
        )
        reference_id = (
            f"{assignment.public_id}:{reminder_date.isoformat()}"
        )
        for student in students:
            has_submitted = (
                db.query(SchoolSubmission.id)
                .filter(
                    SchoolSubmission.assignment_id == assignment.id,
                    SchoolSubmission.student_id == student.public_id,
                )
                .first()
            )
            if has_submitted is not None:
                continue
            exists = (
                db.query(Notification.id)
                .filter(
                    Notification.user_id == student.id,
                    Notification.type == "school_assignment_due",
                    Notification.reference_id == reference_id,
                )
                .first()
            )
            if exists is not None:
                continue

            notification = NotificationService.create(
                db,
                student,
                title="School assignment due today",
                message=(
                    f"'{assignment.title}' is due today. "
                    "Submit your work in CYBREZ."
                ),
                type="school_assignment_due",
                reference_id=reference_id,
            )
            if notification is not None:
                created_count += 1

    return created_count
