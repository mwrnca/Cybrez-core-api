from uuid import UUID
from datetime import date, time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.organization_access import find_record
from app.core.roles import Roles
from app.core.unit_access import UnitAccess, forbidden, require_unit
from app.database.session import get_db
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.school_event import SchoolEvent
from app.models.school_room import SchoolRoom
from app.models.school_schedule import SchoolSchedule
from app.models.school_student import SchoolTerm
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.school import (
    SchoolCourseCreate,
    SchoolCourseEnrollmentCreate,
    SchoolCourseEnrollmentResponse,
    SchoolCourseResponse,
    SchoolCourseUpdate,
    SchoolEventCreate,
    SchoolEventResponse,
    SchoolEventUpdate,
    SchoolRoomCreate,
    SchoolRoomResponse,
    SchoolRoomUpdate,
    SchoolScheduleCreate,
    SchoolScheduleResponse,
    SchoolScheduleUpdate,
    SchoolStudentDirectInviteCreate,
    SchoolStudentDirectInviteResponse,
)
from app.schemas.invitation import InvitationCreate
from app.services.calendar_service import my_classes
from app.services.conversation_service import ConversationService
from app.services.invitation_service import InvitationService
from app.services.notification_service import NotificationService
from app.services.school_student_service import SchoolStudentService
from app.repositories.user_repository import UserRepository


router = APIRouter(
    prefix="/organizations/{organization_public_id}/school",
    tags=["School"],
)


@router.post(
    "/invitations/direct-message",
    response_model=SchoolStudentDirectInviteResponse,
    status_code=status.HTTP_201_CREATED,
)
def invite_student_by_direct_message(
    organization_public_id: UUID,
    data: SchoolStudentDirectInviteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _require_school_membership(
        db,
        organization_public_id,
        current_user,
    )
    unit = (
        require_unit(db, organization_public_id, data.unit_id)
        if data.unit_id
        else None
    )
    access = UnitAccess(db, organization_public_id, current_user)
    if not access.can_admit_students(unit.id if unit else None):
        raise forbidden(
            "Only the school's admins, the Registry and the head of the "
            "department can invite students."
        )
    invitee = UserRepository.get_by_email(db, str(data.email))
    if invitee is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No CYBREZ account found for that email.",
        )
    try:
        invitation = InvitationService.create_invitation(
            db,
            organization,
            InvitationCreate(email=data.email, role=Roles.STUDENT),
            unit,
            current_user,
        )
        invitation_link = InvitationService.get_invitation_link(invitation)
        conversation = ConversationService.start_direct_message(
            db,
            current_user,
            invitee,
            (
                f"You've been invited to join {organization.name} as a student. "
                f"Accept the invitation: {invitation_link}"
            ),
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    return {
        "invitation_id": invitation.public_id,
        "acceptance_url": invitation_link,
        "conversation_id": conversation["public_id"],
    }


def _require_school_membership(
    db: Session,
    organization_id: UUID,
    user: User,
    *,
    manage: bool = False,
) -> tuple[Organization, Membership]:
    organization = OrganizationRepository.get_by_public_id(db, organization_id)
    if organization is None or organization.organization_type != "school":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School organization not found.",
        )

    membership = MembershipRepository.get_by_user_and_organization(
        db,
        user.public_id,
        organization.public_id,
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this school.",
        )

    if manage and membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage school resources.",
        )

    return organization, membership


def _get_room(
    db: Session,
    organization_id: UUID,
    room_id: UUID,
) -> SchoolRoom:
    room = (
        db.query(SchoolRoom)
        .filter(
            SchoolRoom.public_id == room_id,
            SchoolRoom.organization_id == organization_id,
        )
        .first()
    )
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found.",
        )
    return room


def _get_course(
    db: Session,
    organization_id: UUID,
    course_id: UUID,
) -> SchoolCourse:
    course = (
        db.query(SchoolCourse)
        .filter(
            SchoolCourse.public_id == course_id,
            SchoolCourse.organization_id == organization_id,
        )
        .first()
    )
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found.",
        )
    return course


def _require_lecturer_membership(
    db: Session,
    organization_id: UUID,
    lecturer_id: UUID,
) -> None:
    membership = MembershipRepository.get_by_user_and_organization(
        db,
        lecturer_id,
        organization_id,
    )
    if membership is None or membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The lecturer must be a member of this school.",
        )


def _require_course_staff(
    course: SchoolCourse,
    membership: Membership,
    user: User,
) -> None:
    if membership.role in {Roles.OWNER, Roles.ADMIN}:
        return
    if course.lecturer_id == user.public_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only this course's lecturer or a school admin can manage enrollment.",
    )


def _course_unit(
    db: Session, organization_id: UUID, user: User, unit_id: UUID | None
) -> OrganizationUnit | None:
    """Admins use any department. A head only uses the ones they lead."""
    unit = require_unit(db, organization_id, unit_id) if unit_id else None
    _require_course_manager(db, organization_id, user, unit.id if unit else None)
    return unit


def _require_course_manager(
    db: Session, organization_id: UUID, user: User, unit_id: int | None
) -> None:
    access = UnitAccess(db, organization_id, user)
    if not access.is_admin and unit_id not in access.managed:
        raise forbidden(
            "Choose a department you lead."
            if access.managed
            else "You do not have permission to manage school resources."
        )


def _save_course(db: Session, course: SchoolCourse) -> SchoolCourse:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another course already has this code.",
        )
    db.refresh(course)
    return course


def _get_term(db: Session, organization_id: UUID, term_id: UUID) -> SchoolTerm:
    term = find_record(db, SchoolTerm, organization_id, term_id, "Semester")
    if term.starts_on is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose a semester with dates.",
        )
    return term


def _lock_school_organization(
    db: Session,
    organization_id: UUID,
) -> None:
    organization = (
        db.query(Organization)
        .filter(Organization.public_id == organization_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School organization not found.",
        )


def _ensure_schedule_available(
    db: Session,
    organization_id: UUID,
    course: SchoolCourse,
    room: SchoolRoom,
    weekday: int,
    start_time: time,
    end_time: time,
    *,
    lecturer_id: UUID | None = None,
    term_id: int | None = None,
    exclude_schedule_id: int | None = None,
) -> None:
    overlapping = (
        db.query(SchoolSchedule)
        .join(SchoolCourse, SchoolSchedule.course_id == SchoolCourse.id)
        .filter(
            SchoolSchedule.organization_id == organization_id,
            SchoolSchedule.weekday == weekday,
            SchoolSchedule.start_time < end_time,
            SchoolSchedule.end_time > start_time,
        )
    )
    if term_id is not None:
        # The same room and hour are free again in another semester.
        overlapping = overlapping.filter(
            or_(SchoolSchedule.term_id.is_(None), SchoolSchedule.term_id == term_id)
        )
    if exclude_schedule_id is not None:
        overlapping = overlapping.filter(SchoolSchedule.id != exclude_schedule_id)

    if overlapping.filter(SchoolSchedule.room_id == room.id).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This room is already booked during that time.",
        )

    assigned_lecturer_id = lecturer_id or course.lecturer_id
    if (
        overlapping.filter(
            SchoolCourse.lecturer_id == assigned_lecturer_id,
        ).first()
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This lecturer already has a class during that time.",
        )


def _notify_class_change(
    db: Session,
    schedule: SchoolSchedule,
    course: SchoolCourse,
    message: str,
    previous_lecturer_id: UUID | None = None,
) -> None:
    lecturer_ids = {course.lecturer_id}
    if previous_lecturer_id is not None:
        lecturer_ids.add(previous_lecturer_id)
    for lecturer_id in lecturer_ids:
        lecturer = db.query(User).filter(User.public_id == lecturer_id).first()
        if lecturer is not None:
            NotificationService.create(
                db,
                lecturer,
                title="Class schedule changed",
                message=message,
                type="class_change",
                reference_id=str(schedule.public_id),
            )


@router.get(
    "/rooms",
    response_model=list[SchoolRoomResponse],
)
def list_rooms(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user
    )
    return (
        db.query(SchoolRoom)
        .filter(SchoolRoom.organization_id == organization.public_id)
        .order_by(SchoolRoom.name.asc())
        .all()
    )


@router.post(
    "/rooms",
    response_model=SchoolRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_room(
    organization_public_id: UUID,
    data: SchoolRoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    room = SchoolRoom(organization_id=organization.public_id, name=data.name)
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@router.put(
    "/rooms/{room_public_id}",
    response_model=SchoolRoomResponse,
)
def update_room(
    organization_public_id: UUID,
    room_public_id: UUID,
    data: SchoolRoomUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(db, organization_public_id, current_user, manage=True)
    room = _get_room(db, organization_public_id, room_public_id)
    if data.name is not None:
        room.name = data.name
    db.commit()
    db.refresh(room)
    return room


@router.get(
    "/courses",
    response_model=list[SchoolCourseResponse],
)
def list_courses(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _require_school_membership(
        db, organization_public_id, current_user
    )
    courses = db.query(SchoolCourse).filter(
        SchoolCourse.organization_id == organization.public_id
    )
    if membership.role == Roles.STUDENT:
        courses = courses.filter(
            SchoolCourse.enrollments.any(
                SchoolCourseEnrollment.student_id == current_user.public_id
            )
        )
    return courses.order_by(SchoolCourse.name.asc()).all()


@router.post(
    "/courses/{course_public_id}/students",
    response_model=SchoolCourseEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def enroll_student(
    organization_public_id: UUID,
    course_public_id: UUID,
    data: SchoolCourseEnrollmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, manager_membership = _require_school_membership(
        db, organization_public_id, current_user
    )
    course = _get_course(db, organization_public_id, course_public_id)
    if organization.school_level != "higher":
        _require_course_staff(course, manager_membership, current_user)
    student_membership = MembershipRepository.get_by_user_and_organization(
        db, data.student_id, organization_public_id
    )
    if student_membership is None or student_membership.role != Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The enrolled user must have the student role in this school.",
        )
    existing = (
        db.query(SchoolCourseEnrollment)
        .filter(
            SchoolCourseEnrollment.course_id == course.id,
            SchoolCourseEnrollment.student_id == data.student_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The student is already enrolled in this course.",
        )
    student = SchoolStudentService.get(db, organization_public_id, data.student_id)
    if student is not None and student.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This student is {student.status}.",
        )
    if organization.school_level == "higher":
        # Here students register, and their head approves. Only the people who
        # admit the student may skip that.
        access = UnitAccess(db, organization_public_id, current_user)
        if not access.can_admit_students(student.unit_id if student else None):
            raise forbidden(
                "Students register for courses, and the head of their department "
                "approves."
            )
    term = SchoolStudentService.current_term(db, organization_public_id)
    enrollment = SchoolCourseEnrollment(
        course_id=course.id,
        student_id=data.student_id,
        term_id=term.id if term else None,
    )
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)
    return enrollment


@router.post(
    "/courses",
    response_model=SchoolCourseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_course(
    organization_public_id: UUID,
    data: SchoolCourseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user
    )
    unit = _course_unit(db, organization.public_id, current_user, data.unit_id)
    _lock_school_organization(db, organization.public_id)
    _require_lecturer_membership(db, organization.public_id, data.lecturer_id)
    course = SchoolCourse(
        organization_id=organization.public_id,
        name=data.name,
        lecturer_id=data.lecturer_id,
        code=data.code,
        unit_id=unit.id if unit else None,
    )
    db.add(course)
    return _save_course(db, course)


@router.put(
    "/courses/{course_public_id}",
    response_model=SchoolCourseResponse,
)
def update_course(
    organization_public_id: UUID,
    course_public_id: UUID,
    data: SchoolCourseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(db, organization_public_id, current_user)
    if data.lecturer_id is not None:
        _lock_school_organization(db, organization_public_id)
    course = _get_course(db, organization_public_id, course_public_id)
    _require_course_manager(db, organization_public_id, current_user, course.unit_id)
    if "unit_id" in data.model_fields_set:
        unit = _course_unit(db, organization_public_id, current_user, data.unit_id)
        course.unit_id = unit.id if unit else None
    if "code" in data.model_fields_set:
        course.code = data.code
    if data.name is not None:
        course.name = data.name
    if data.lecturer_id is not None:
        _require_lecturer_membership(
            db, organization_public_id, data.lecturer_id
        )
        if data.lecturer_id != course.lecturer_id:
            schedules = (
                db.query(SchoolSchedule)
                .filter(SchoolSchedule.course_id == course.id)
                .all()
            )
            for schedule in schedules:
                _ensure_schedule_available(
                    db,
                    organization_public_id,
                    course,
                    schedule.room,
                    schedule.weekday,
                    schedule.start_time,
                    schedule.end_time,
                    lecturer_id=data.lecturer_id,
                    exclude_schedule_id=schedule.id,
                    term_id=schedule.term_id,
                )
        course.lecturer_id = data.lecturer_id
    return _save_course(db, course)


@router.get(
    "/schedules",
    response_model=list[SchoolScheduleResponse],
)
def list_schedules(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _require_school_membership(
        db, organization_public_id, current_user
    )
    schedules = (
        db.query(SchoolSchedule)
        .options(
            joinedload(SchoolSchedule.course).joinedload(SchoolCourse.lecturer),
            joinedload(SchoolSchedule.room),
        )
        .filter(SchoolSchedule.organization_id == organization.public_id)
    )
    if membership.role == Roles.STUDENT:
        schedules = schedules.join(
            SchoolCourse, SchoolSchedule.course_id == SchoolCourse.id
        ).filter(my_classes(current_user))
    elif membership.role not in {Roles.OWNER, Roles.ADMIN}:
        schedules = schedules.filter(
            SchoolSchedule.course.has(
                SchoolCourse.lecturer_id == current_user.public_id
            )
        )
    return schedules.order_by(
        SchoolSchedule.weekday,
        SchoolSchedule.start_time,
    ).all()


@router.post(
    "/schedules",
    response_model=SchoolScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_schedule(
    organization_public_id: UUID,
    data: SchoolScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    _lock_school_organization(db, organization.public_id)
    course = _get_course(db, organization.public_id, data.course_id)
    room = _get_room(db, organization.public_id, data.room_id)
    term = (
        _get_term(db, organization.public_id, data.term_id) if data.term_id else None
    )
    _ensure_schedule_available(
        db,
        organization.public_id,
        course,
        room,
        data.weekday,
        data.start_time,
        data.end_time,
        term_id=term.id if term else None,
    )
    schedule = SchoolSchedule(
        organization_id=organization.public_id,
        course_id=course.id,
        room_id=room.id,
        term_id=term.id if term else None,
        weekday=data.weekday,
        start_time=data.start_time,
        end_time=data.end_time,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    _notify_class_change(
        db,
        schedule,
        course,
        f"'{course.name}' was added to your timetable.",
    )
    return schedule


@router.put(
    "/schedules/{schedule_public_id}",
    response_model=SchoolScheduleResponse,
)
def update_schedule(
    organization_public_id: UUID,
    schedule_public_id: UUID,
    data: SchoolScheduleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    _lock_school_organization(db, organization_public_id)
    schedule = (
        db.query(SchoolSchedule)
        .filter(
            SchoolSchedule.public_id == schedule_public_id,
            SchoolSchedule.organization_id == organization_public_id,
        )
        .first()
    )
    if schedule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Class schedule not found.",
        )

    previous_lecturer_id = schedule.course.lecturer_id
    course = (
        _get_course(db, organization_public_id, data.course_id)
        if data.course_id is not None
        else schedule.course
    )
    room = (
        _get_room(db, organization_public_id, data.room_id)
        if data.room_id is not None
        else schedule.room
    )
    weekday = data.weekday if data.weekday is not None else schedule.weekday
    start_time = data.start_time if data.start_time is not None else schedule.start_time
    end_time = data.end_time if data.end_time is not None else schedule.end_time

    if end_time <= start_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="End time must be after start time.",
        )

    term_id = schedule.term_id
    if "term_id" in data.model_fields_set:
        term_id = (
            _get_term(db, organization_public_id, data.term_id).id
            if data.term_id
            else None
        )

    _ensure_schedule_available(
        db,
        organization_public_id,
        course,
        room,
        weekday,
        start_time,
        end_time,
        term_id=term_id,
        exclude_schedule_id=schedule.id,
    )

    schedule.course_id = course.id
    schedule.room_id = room.id
    schedule.term_id = term_id
    schedule.weekday = weekday
    schedule.start_time = start_time
    schedule.end_time = end_time
    db.commit()
    db.refresh(schedule)
    _notify_class_change(
        db,
        schedule,
        course,
        f"'{course.name}' class schedule was changed.",
        previous_lecturer_id,
    )
    return schedule


@router.get(
    "/events",
    response_model=list[SchoolEventResponse],
)
def list_events(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = _require_school_membership(
        db, organization_public_id, current_user
    )
    events = db.query(SchoolEvent).filter(
        SchoolEvent.organization_id == organization.public_id
    )
    if membership.role == Roles.STUDENT:
        events = events.filter(SchoolEvent.event_date >= date.today())
    return events.order_by(SchoolEvent.event_date, SchoolEvent.event_time).all()


@router.post(
    "/events",
    response_model=SchoolEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_event(
    organization_public_id: UUID,
    data: SchoolEventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    event = SchoolEvent(
        organization_id=organization.public_id,
        title=data.title,
        event_date=data.event_date,
        event_time=data.event_time,
        place=data.place,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.put(
    "/events/{event_public_id}",
    response_model=SchoolEventResponse,
)
def update_event(
    organization_public_id: UUID,
    event_public_id: UUID,
    data: SchoolEventUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    event = (
        db.query(SchoolEvent)
        .filter(
            SchoolEvent.public_id == event_public_id,
            SchoolEvent.organization_id == organization_public_id,
        )
        .first()
    )
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School event not found.",
        )

    if data.title is not None:
        event.title = data.title
    if data.event_date is not None:
        event.event_date = data.event_date
    if data.event_time is not None:
        event.event_time = data.event_time
    if data.place is not None:
        event.place = data.place
    db.commit()
    db.refresh(event)
    return event
