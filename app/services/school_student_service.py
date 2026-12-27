"""Rules for students: admission, status, registration and classes."""
from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session, joinedload

from app.core.organization_access import lock_organization
from app.core.roles import Roles
from app.core.unit_access import UnitAccess, UnitTree
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.school_student import (
    SchoolProgrammeCourse,
    SchoolRegistration,
    SchoolStudent,
    SchoolStudentStatusChange,
    SchoolTerm,
)
from app.models.user import User
from app.services.notification_service import NotificationService


def local_today() -> date:
    return datetime.now().astimezone().date()


class SchoolStudentService:
    # --- Records ------------------------------------------------------------

    @staticmethod
    def get(db: Session, organization_id: UUID, user_id: UUID) -> SchoolStudent | None:
        return (
            db.query(SchoolStudent)
            .filter(
                SchoolStudent.organization_id == organization_id,
                SchoolStudent.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def ensure(
        db: Session,
        organization_id: UUID,
        user_id: UUID,
        unit: OrganizationUnit | None = None,
    ) -> SchoolStudent:
        """Every student has a record. The caller saves (commits)."""
        student = SchoolStudentService.get(db, organization_id, user_id)
        if student is None:
            student = SchoolStudent(organization_id=organization_id, user_id=user_id)
            db.add(student)
        if unit is not None:
            student.unit_id = unit.id
        db.flush()
        return student

    @staticmethod
    def is_basic(db: Session, organization_id: UUID) -> bool:
        """Primary and secondary schools use classes, not programmes."""
        level = (
            db.query(Organization.school_level)
            .filter(Organization.public_id == organization_id)
            .scalar()
        )
        return level == "basic"

    @staticmethod
    def is_complete(student: SchoolStudent, basic: bool) -> bool:
        return bool(
            student.admission_number
            and student.unit_id
            and (basic or (student.programme_id and student.year))
        )

    @staticmethod
    def move_to(db: Session, student: SchoolStudent, unit: OrganizationUnit) -> None:
        """A student is in one department or class. The caller saves."""
        db.query(OrganizationUnitMembership).filter(
            OrganizationUnitMembership.organization_id == student.organization_id,
            OrganizationUnitMembership.user_id == student.user_id,
        ).delete()
        db.add(
            OrganizationUnitMembership(
                organization_unit_id=unit.id,
                organization_id=student.organization_id,
                user_id=student.user_id,
                is_main=True,
            )
        )
        student.unit_id = unit.id

    @staticmethod
    def change_status(
        db: Session, student: SchoolStudent, new: str, reason: str, actor: User
    ) -> None:
        db.refresh(student, with_for_update=True)
        if new == student.status:
            raise ValueError(f"This student is already {new}.")
        db.add(
            SchoolStudentStatusChange(
                student_id=student.id, from_status=student.status, to_status=new,
                reason=reason, changed_by=actor.public_id,
            )
        )
        student.status = new
        db.commit()
        db.refresh(student)
        NotificationService.create(
            db, student.user, title="Your student status changed",
            message=f"Your status is now {new}. Reason: {reason}",
            type="student_status", reference_id=str(student.organization_id),
        )

    @staticmethod
    def require_active(db: Session, organization_id: UUID, user_id: UUID) -> None:
        """Only active students register or hand in work."""
        student = SchoolStudentService.get(db, organization_id, user_id)
        if student is not None and student.status != "active":
            raise PermissionError(
                f"Your status is {student.status}, so you can only read. "
                "Ask your school if this is wrong."
            )

    # --- Semesters ----------------------------------------------------------

    @staticmethod
    def current_term(db: Session, organization_id: UUID) -> SchoolTerm | None:
        today = local_today()
        return (
            db.query(SchoolTerm)
            .filter(
                SchoolTerm.organization_id == organization_id,
                SchoolTerm.starts_on <= today,
                SchoolTerm.ends_on >= today,
            )
            .order_by(SchoolTerm.starts_on.desc())
            .first()
        )

    @staticmethod
    def registration_open(term: SchoolTerm) -> bool:
        return (
            term.registration_opens_on is not None
            and term.registration_opens_on <= local_today() <= term.registration_closes_on
        )

    @staticmethod
    def open_term(db: Session, organization_id: UUID) -> SchoolTerm | None:
        today = local_today()
        return (
            db.query(SchoolTerm)
            .filter(
                SchoolTerm.organization_id == organization_id,
                SchoolTerm.registration_opens_on <= today,
                SchoolTerm.registration_closes_on >= today,
            )
            .order_by(SchoolTerm.starts_on)
            .first()
        )

    # --- Courses ------------------------------------------------------------

    @staticmethod
    def taken(db: Session, organization_id: UUID, user_id: UUID):
        return (
            db.query(SchoolCourseEnrollment)
            .join(SchoolCourse, SchoolCourse.id == SchoolCourseEnrollment.course_id)
            .options(
                joinedload(SchoolCourseEnrollment.course).joinedload(
                    SchoolCourse.lecturer
                ),
                joinedload(SchoolCourseEnrollment.term),
            )
            .filter(
                SchoolCourse.organization_id == organization_id,
                SchoolCourseEnrollment.student_id == user_id,
            )
            .order_by(SchoolCourse.name)
        )

    @staticmethod
    def offered(db: Session, student: SchoolStudent, term: SchoolTerm):
        query = (
            db.query(SchoolProgrammeCourse)
            .options(
                joinedload(SchoolProgrammeCourse.course).joinedload(
                    SchoolCourse.lecturer
                )
            )
            .filter(
                SchoolProgrammeCourse.programme_id == student.programme_id,
                SchoolProgrammeCourse.year == student.year,
            )
        )
        if term.number is not None:
            query = query.filter(SchoolProgrammeCourse.semester == term.number)
        return query.order_by(
            SchoolProgrammeCourse.semester, SchoolProgrammeCourse.id
        ).all()

    @staticmethod
    def registration_problem(
        db: Session, student: SchoolStudent, term: SchoolTerm | None
    ) -> str | None:
        if SchoolStudentService.is_basic(db, student.organization_id):
            return "Your school adds your subjects for you."
        if student.status != "active":
            return f"Your status is {student.status}, so you cannot register."
        if not SchoolStudentService.is_complete(student, basic=False):
            return "Your student record is not complete yet. Ask your department."
        if term is None:
            return "Registration is not open now."
        return None

    @staticmethod
    def register(
        db: Session, student: SchoolStudent, course_ids: list[UUID]
    ) -> SchoolRegistration:
        lock_organization(db, student.organization_id)
        db.refresh(student)
        term = SchoolStudentService.open_term(db, student.organization_id)
        problem = SchoolStudentService.registration_problem(db, student, term)
        if problem:
            raise ValueError(problem)
        registration = (
            db.query(SchoolRegistration)
            .filter(
                SchoolRegistration.student_id == student.id,
                SchoolRegistration.term_id == term.id,
            )
            .first()
        )
        if registration is not None and registration.status != "returned":
            raise ValueError(
                f"Your registration for {term.name} is already {registration.status}."
            )
        taken = {
            enrollment.course_id
            for enrollment in SchoolStudentService.taken(
                db, student.organization_id, student.user_id
            )
        }
        offered = {
            offer.course.public_id: offer
            for offer in SchoolStudentService.offered(db, student, term)
            if offer.course_id not in taken
        }
        chosen = set(course_ids)
        if not chosen <= set(offered):
            raise ValueError("Choose only courses offered for your programme and year.")
        missing = [
            offer.course.name
            for public_id, offer in offered.items()
            if offer.is_required and public_id not in chosen
        ]
        if missing:
            raise ValueError(f"These courses are required: {', '.join(missing)}.")
        if registration is None:
            registration = SchoolRegistration(
                organization_id=student.organization_id,
                student_id=student.id, term_id=term.id,
            )
            db.add(registration)
        registration.status = "submitted"
        registration.note = registration.decided_by = registration.decided_at = None
        registration.courses = [offered[public_id].course for public_id in chosen]
        db.commit()
        tree = UnitTree(db, student.organization_id)
        for head in db.query(User).filter(
            User.public_id.in_(tree.approvers(student.unit_id, student.user_id))
        ).all():
            NotificationService.create(
                db, head, title="Course registration to check",
                message=f"{student.user.full_name} registered for {term.name}.",
                type="course_registration", reference_id=str(student.organization_id),
            )
        return registration

    @staticmethod
    def can_decide(
        access: UnitAccess, registration: SchoolRegistration, user: User
    ) -> bool:
        student = registration.student
        return registration.status == "submitted" and access.tree.can_approve(
            user.public_id, student.unit_id, student.user_id
        )

    @staticmethod
    def decide(
        db: Session,
        registration: SchoolRegistration,
        user: User,
        approve: bool,
        note: str | None = None,
    ) -> None:
        db.refresh(registration, with_for_update=True)
        student = registration.student
        access = UnitAccess(db, registration.organization_id, user)
        if registration.status != "submitted":
            raise ValueError("This registration is already answered.")
        if not SchoolStudentService.can_decide(access, registration, user):
            raise PermissionError(
                "Only the head of the student's department can answer this."
            )
        if approve:
            if student.status != "active":
                raise ValueError(f"This student is {student.status}.")
            for course in registration.courses:
                SchoolStudentService.enroll(
                    db, course, student.user_id, registration.term_id
                )
        registration.status = "approved" if approve else "returned"
        registration.note = note
        registration.decided_by = user.public_id
        registration.decided_at = datetime.now(timezone.utc)
        db.commit()
        word = "approved" if approve else "returned"
        NotificationService.create(
            db, student.user, title=f"Course registration {word}",
            message=f"Your registration for {registration.term.name} was {word}."
            + (f" {note}" if note else ""),
            type="course_registration", reference_id=str(registration.organization_id),
        )

    @staticmethod
    def enroll(
        db: Session, course: SchoolCourse, user_id: UUID, term_id: int | None
    ) -> bool:
        """Add a student to a course once. The caller saves (commits)."""
        exists = (
            db.query(SchoolCourseEnrollment.id)
            .filter(
                SchoolCourseEnrollment.course_id == course.id,
                SchoolCourseEnrollment.student_id == user_id,
            )
            .first()
        )
        if exists:
            return False
        db.add(
            SchoolCourseEnrollment(
                course_id=course.id, student_id=user_id, term_id=term_id
            )
        )
        db.flush()
        return True

    @staticmethod
    def add_class(
        db: Session, course: SchoolCourse, unit: OrganizationUnit
    ) -> tuple[int, int]:
        """Put every active learner of a class (and its streams) in a subject."""
        lock_organization(db, course.organization_id)
        units = UnitTree(db, course.organization_id).below([unit.id])
        term = SchoolStudentService.current_term(db, course.organization_id)
        learners = (
            db.query(SchoolStudent)
            .join(
                Membership,
                (Membership.user_id == SchoolStudent.user_id)
                & (Membership.organization_id == SchoolStudent.organization_id),
            )
            .filter(
                SchoolStudent.organization_id == course.organization_id,
                SchoolStudent.unit_id.in_(units),
                SchoolStudent.status == "active",
                Membership.role == Roles.STUDENT,
            )
            .all()
        )
        added = sum(
            SchoolStudentService.enroll(
                db, course, learner.user_id, term.id if term else None
            )
            for learner in learners
        )
        db.commit()
        return added, len(learners) - added
