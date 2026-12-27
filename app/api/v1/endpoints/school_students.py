"""Programmes, semesters, student records and course registration."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.api.dependencies import get_current_user
from app.core.organization_access import find_record, require_organization
from app.core.roles import Roles
from app.core.unit_access import UnitAccess, forbidden, require_unit
from app.database.session import get_db
from app.models.membership import Membership
from app.models.school_assignment import SchoolAssignment, SchoolSubmission
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.school_schedule import SchoolSchedule
from app.models.school_student import (
    SchoolProgramme,
    SchoolProgrammeCourse,
    SchoolRegistration,
    SchoolStudent,
    SchoolStudentStatusChange,
    SchoolTerm,
)
from app.models.user import User
from app.schemas.school_student import (
    ClassAdd,
    ClassAdded,
    CoursePerson,
    ProgrammeCourseInput,
    ProgrammeCourseResponse,
    ProgrammeInput,
    ProgrammeResponse,
    RegistrationInput,
    RegistrationNote,
    RegistrationOptions,
    RegistrationResponse,
    StatusUpdate,
    StudentDetail,
    StudentHome,
    StudentResponse,
    StudentStatus,
    StudentUpdate,
    TermInput,
    TermResponse,
)
from app.services.calendar_service import my_classes
from app.services.school_student_service import SchoolStudentService, local_today

router = APIRouter(
    prefix="/organizations/{organization_id}/school", tags=["School students"]
)


def _school(db: Session, organization_id: UUID, user: User) -> UnitAccess:
    require_organization(db, organization_id, user, organization_type="school")
    return UnitAccess(db, organization_id, user)


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _bad_request(error: Exception | str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))


def _not_found(what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found."
    )


# --- Programmes --------------------------------------------------------------


def _can_run(access: UnitAccess, unit_id: int | None) -> bool:
    """Admins, and the head of the department it belongs to."""
    return access.is_admin or (unit_id is not None and unit_id in access.managed)


def _programme(db, organization_id, programme_id, access=None) -> SchoolProgramme:
    programme = find_record(
        db, SchoolProgramme, organization_id, programme_id, "Programme"
    )
    if access is not None and not _can_run(access, programme.unit_id):
        raise forbidden()
    return programme


def _describe_programme(db: Session, access: UnitAccess, programme) -> dict:
    return {
        "public_id": programme.public_id,
        "name": programme.name,
        "years": programme.years,
        "unit_id": programme.unit.public_id if programme.unit else None,
        "unit_name": programme.unit.name if programme.unit else None,
        "student_count": db.query(func.count(SchoolStudent.id))
        .filter(SchoolStudent.programme_id == programme.id)
        .scalar(),
        "can_manage": _can_run(access, programme.unit_id),
    }


def _save_programme(
    db: Session, access: UnitAccess, organization_id: UUID, programme, data
) -> dict:
    unit = require_unit(db, organization_id, data.unit_id) if data.unit_id else None
    if not _can_run(access, unit.id if unit else None):
        raise forbidden("Choose a department you lead.")
    programme.name, programme.years = data.name, data.years
    programme.unit_id = unit.id if unit else None
    db.add(programme)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflict("There is already a programme with this name.")
    db.refresh(programme)
    return _describe_programme(db, access, programme)


@router.get("/programmes", response_model=list[ProgrammeResponse])
def list_programmes(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    return [
        _describe_programme(db, access, programme)
        for programme in db.query(SchoolProgramme)
        .options(joinedload(SchoolProgramme.unit))
        .filter(SchoolProgramme.organization_id == organization_id)
        .order_by(SchoolProgramme.name)
        .all()
    ]


@router.post(
    "/programmes", response_model=ProgrammeResponse, status_code=status.HTTP_201_CREATED
)
def create_programme(
    organization_id: UUID,
    data: ProgrammeInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    programme = SchoolProgramme(organization_id=organization_id)
    return _save_programme(db, access, organization_id, programme, data)


@router.put("/programmes/{programme_id}", response_model=ProgrammeResponse)
def update_programme(
    organization_id: UUID,
    programme_id: UUID,
    data: ProgrammeInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    programme = _programme(db, organization_id, programme_id, access)
    return _save_programme(db, access, organization_id, programme, data)


@router.delete("/programmes/{programme_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_programme(
    organization_id: UUID,
    programme_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    programme = _programme(db, organization_id, programme_id, access)
    if (
        db.query(SchoolStudent.id)
        .filter(SchoolStudent.programme_id == programme.id)
        .first()
    ):
        raise _conflict("Students study this programme. Move them first.")
    db.delete(programme)
    db.commit()


def _describe_offer(offer: SchoolProgrammeCourse) -> dict:
    return {
        "course_id": offer.course.public_id,
        "code": offer.course.code,
        "name": offer.course.name,
        "lecturer_name": offer.course.lecturer_name,
        "year": offer.year,
        "semester": offer.semester,
        "is_required": offer.is_required,
    }


@router.get(
    "/programmes/{programme_id}/courses", response_model=list[ProgrammeCourseResponse]
)
def list_programme_courses(
    organization_id: UUID,
    programme_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _school(db, organization_id, current_user)
    programme = _programme(db, organization_id, programme_id)
    return [
        _describe_offer(offer)
        for offer in db.query(SchoolProgrammeCourse)
        .options(
            joinedload(SchoolProgrammeCourse.course).joinedload(SchoolCourse.lecturer)
        )
        .filter(SchoolProgrammeCourse.programme_id == programme.id)
        .order_by(
            SchoolProgrammeCourse.year,
            SchoolProgrammeCourse.semester,
            SchoolProgrammeCourse.id,
        )
    ]


@router.put(
    "/programmes/{programme_id}/courses/{course_id}",
    response_model=ProgrammeCourseResponse,
)
def set_programme_course(
    organization_id: UUID,
    programme_id: UUID,
    course_id: UUID,
    data: ProgrammeCourseInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    programme = _programme(db, organization_id, programme_id, access)
    course = find_record(db, SchoolCourse, organization_id, course_id, "Course")
    if data.year > programme.years:
        raise _bad_request(f"This programme has only {programme.years} years.")
    offer = (
        db.query(SchoolProgrammeCourse)
        .filter(
            SchoolProgrammeCourse.programme_id == programme.id,
            SchoolProgrammeCourse.course_id == course.id,
        )
        .first()
    ) or SchoolProgrammeCourse(programme_id=programme.id, course_id=course.id)
    for key, value in data.model_dump().items():
        setattr(offer, key, value)
    db.add(offer)
    db.commit()
    db.refresh(offer)
    return _describe_offer(offer)


@router.delete(
    "/programmes/{programme_id}/courses/{course_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_programme_course(
    organization_id: UUID,
    programme_id: UUID,
    course_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    programme = _programme(db, organization_id, programme_id, access)
    course = find_record(db, SchoolCourse, organization_id, course_id, "Course")
    db.query(SchoolProgrammeCourse).filter(
        SchoolProgrammeCourse.programme_id == programme.id,
        SchoolProgrammeCourse.course_id == course.id,
    ).delete()
    db.commit()


# --- Semesters ----------------------------------------------------------------


def _describe_term(db: Session, term: SchoolTerm | None) -> dict | None:
    if term is None:
        return None
    current = SchoolStudentService.current_term(db, term.organization_id)
    return {
        **{
            key: getattr(term, key)
            for key in (
                "public_id", "name", "number", "starts_on", "ends_on",
                "registration_opens_on", "registration_closes_on",
            )
        },
        "is_current": current is not None and current.id == term.id,
        "registration_open": SchoolStudentService.registration_open(term),
    }


def _save_term(db: Session, term: SchoolTerm, data: TermInput) -> dict:
    for key, value in data.model_dump().items():
        setattr(term, key, value)
    db.add(term)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflict("There is already a semester with this name.")
    db.refresh(term)
    return _describe_term(db, term)


def _require_registry(access: UnitAccess) -> None:
    if not access.is_admin and not access.has_function("registry"):
        raise forbidden("Only admins and the Registry can change semesters.")


@router.get("/terms", response_model=list[TermResponse])
def list_terms(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _school(db, organization_id, current_user)
    return [
        _describe_term(db, term)
        for term in db.query(SchoolTerm)
        .filter(SchoolTerm.organization_id == organization_id)
        .order_by(SchoolTerm.starts_on.desc().nullslast())
        .all()
    ]


@router.post("/terms", response_model=TermResponse, status_code=status.HTTP_201_CREATED)
def create_term(
    organization_id: UUID,
    data: TermInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_registry(_school(db, organization_id, current_user))
    return _save_term(db, SchoolTerm(organization_id=organization_id), data)


@router.put("/terms/{term_id}", response_model=TermResponse)
def update_term(
    organization_id: UUID,
    term_id: UUID,
    data: TermInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_registry(_school(db, organization_id, current_user))
    term = find_record(db, SchoolTerm, organization_id, term_id, "Semester")
    if term.starts_on is None:
        raise _conflict("This one keeps the courses from before semesters.")
    return _save_term(db, term, data)


# --- Student records ----------------------------------------------------------


def _describe_student(student: SchoolStudent, access: UnitAccess, basic: bool) -> dict:
    return {
        "user_id": student.user_id,
        "full_name": student.user.full_name,
        "email": student.user.email,
        "admission_number": student.admission_number,
        "unit_id": student.unit.public_id if student.unit else None,
        "unit_name": student.unit.name if student.unit else None,
        "programme_id": student.programme.public_id if student.programme else None,
        "programme_name": student.programme.name if student.programme else None,
        "year": student.year,
        "intake": student.intake,
        "status": student.status,
        "is_complete": SchoolStudentService.is_complete(student, basic),
        "can_edit": access.can_admit_students(student.unit_id),
    }


def _describe_enrollment(enrollment: SchoolCourseEnrollment) -> dict:
    return {
        "course_id": enrollment.course.public_id,
        "code": enrollment.course.code,
        "name": enrollment.course.name,
        "lecturer_name": enrollment.course.lecturer_name,
        "term_name": enrollment.term.name if enrollment.term else None,
    }


def _student(
    db: Session, access: UnitAccess, organization_id: UUID, user_id: UUID,
    *, edit: bool = False,
) -> SchoolStudent:
    """The student, and the people who may admit them. Nobody else."""
    student = SchoolStudentService.get(db, organization_id, user_id)
    if student is None or not (
        access.can_admit_students(student.unit_id)
        or (not edit and user_id == access.user_id)
    ):
        raise _not_found("Student")
    return student


def _detail(db: Session, access: UnitAccess, student: SchoolStudent) -> dict:
    basic = SchoolStudentService.is_basic(db, student.organization_id)
    history = (
        db.query(SchoolStudentStatusChange)
        .options(joinedload(SchoolStudentStatusChange.actor))
        .filter(SchoolStudentStatusChange.student_id == student.id)
        .order_by(SchoolStudentStatusChange.id)
    )
    return {
        **_describe_student(student, access, basic),
        "history": [
            {
                "from_status": change.from_status,
                "to_status": change.to_status,
                "reason": change.reason,
                "actor_name": change.actor.full_name if change.actor else "Former member",
                "created_at": change.created_at,
            }
            for change in history
        ],
        "courses": [
            _describe_enrollment(enrollment)
            for enrollment in SchoolStudentService.taken(
                db, student.organization_id, student.user_id
            )
        ],
    }


@router.get("/students", response_model=list[StudentResponse])
def list_students(
    organization_id: UUID,
    unit_id: UUID | None = None,
    student_status: StudentStatus | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    everyone = access.is_admin or access.has_function("registry")
    if not everyone and not access.managed:
        raise forbidden("Only the people who admit students can open this list.")
    query = (
        db.query(SchoolStudent)
        .join(User, User.public_id == SchoolStudent.user_id)
        .join(
            Membership,
            (Membership.user_id == SchoolStudent.user_id)
            & (Membership.organization_id == SchoolStudent.organization_id),
        )
        .options(
            joinedload(SchoolStudent.user),
            joinedload(SchoolStudent.unit),
            joinedload(SchoolStudent.programme),
        )
        .filter(
            SchoolStudent.organization_id == organization_id,
            Membership.role == Roles.STUDENT,
        )
    )
    if not everyone:
        query = query.filter(SchoolStudent.unit_id.in_(access.managed))
    if unit_id is not None:
        unit = require_unit(db, organization_id, unit_id)
        query = query.filter(SchoolStudent.unit_id.in_(access.tree.below([unit.id])))
    if student_status is not None:
        query = query.filter(SchoolStudent.status == student_status)
    basic = SchoolStudentService.is_basic(db, organization_id)
    return [
        _describe_student(student, access, basic)
        for student in query.order_by(User.full_name)
    ]


@router.get("/students/{user_id}", response_model=StudentDetail)
def get_student(
    organization_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    return _detail(db, access, _student(db, access, organization_id, user_id))


@router.patch("/students/{user_id}", response_model=StudentDetail)
def update_student(
    organization_id: UUID,
    user_id: UUID,
    data: StudentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    student = _student(db, access, organization_id, user_id, edit=True)
    values = data.model_dump(exclude_unset=True)
    if "unit_id" in values:
        if values["unit_id"] is None:
            raise _bad_request("Choose a department.")
        unit = require_unit(db, organization_id, values["unit_id"])
        if not access.can_admit_students(unit.id):
            raise forbidden("You can only move students inside the part you lead.")
        if unit.id != student.unit_id:
            SchoolStudentService.move_to(db, student, unit)
    if "programme_id" in values:
        student.programme_id = (
            _programme(db, organization_id, values["programme_id"]).id
            if values["programme_id"]
            else None
        )
    for key in ("admission_number", "year", "intake"):
        if key in values:
            setattr(student, key, values[key])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _conflict("Another student already has this admission number.")
    db.expire(student, ["programme"])
    if student.programme and student.year and student.year > student.programme.years:
        years = student.programme.years
        db.rollback()
        raise _bad_request(f"This programme has only {years} years.")
    db.commit()
    db.refresh(student)
    return _detail(db, access, student)


@router.post("/students/{user_id}/status", response_model=StudentDetail)
def change_student_status(
    organization_id: UUID,
    user_id: UUID,
    data: StatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    student = _student(db, access, organization_id, user_id, edit=True)
    try:
        SchoolStudentService.change_status(
            db, student, data.status, data.reason, current_user
        )
    except ValueError as error:
        db.rollback()
        raise _conflict(str(error))
    return _detail(db, access, student)


@router.get("/courses/{course_id}/people", response_model=list[CoursePerson])
def list_course_people(
    organization_id: UUID,
    course_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """A lecturer sees the names and numbers of their own course only."""
    access = _school(db, organization_id, current_user)
    course = find_record(db, SchoolCourse, organization_id, course_id, "Course")
    teaches = access.role != Roles.STUDENT and course.lecturer_id == access.user_id
    if not teaches and not _can_run(access, course.unit_id):
        raise forbidden("Only this course's lecturer can see its students.")
    rows = (
        db.query(User.public_id, User.full_name, SchoolStudent.admission_number)
        .join(
            SchoolCourseEnrollment, SchoolCourseEnrollment.student_id == User.public_id
        )
        .outerjoin(
            SchoolStudent,
            (SchoolStudent.user_id == User.public_id)
            & (SchoolStudent.organization_id == organization_id),
        )
        .filter(SchoolCourseEnrollment.course_id == course.id)
        .order_by(User.full_name)
    )
    return [
        {"user_id": user_id, "full_name": name, "admission_number": number}
        for user_id, name, number in rows
    ]


@router.post("/courses/{course_id}/classes", response_model=ClassAdded)
def add_class_to_course(
    organization_id: UUID,
    course_id: UUID,
    data: ClassAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    if not SchoolStudentService.is_basic(db, organization_id):
        raise _conflict("Here, students register for their own courses.")
    course = find_record(db, SchoolCourse, organization_id, course_id, "Course")
    unit = require_unit(db, organization_id, data.unit_id)
    teaches = access.role != Roles.STUDENT and course.lecturer_id == access.user_id
    if not (teaches or _can_run(access, course.unit_id) or _can_run(access, unit.id)):
        raise forbidden("Only the teacher of the subject or the class can do this.")
    added, already = SchoolStudentService.add_class(db, course, unit)
    return {"added": added, "already_there": already}


# --- Course registration ------------------------------------------------------


def _me(db: Session, organization_id: UUID, access: UnitAccess) -> SchoolStudent:
    student = SchoolStudentService.get(db, organization_id, access.user_id)
    if access.role != Roles.STUDENT or student is None:
        raise forbidden("This page is for students.")
    return student


def _registrations(db: Session, organization_id: UUID):
    return (
        db.query(SchoolRegistration)
        .options(
            joinedload(SchoolRegistration.student).joinedload(SchoolStudent.user),
            joinedload(SchoolRegistration.student).joinedload(SchoolStudent.programme),
            joinedload(SchoolRegistration.term),
            joinedload(SchoolRegistration.decider),
            selectinload(SchoolRegistration.courses).joinedload(SchoolCourse.lecturer),
        )
        .filter(SchoolRegistration.organization_id == organization_id)
        .order_by(SchoolRegistration.id.desc())
    )


def _describe_registration(
    access: UnitAccess, registration: SchoolRegistration | None, user: User
) -> dict | None:
    if registration is None:
        return None
    student = registration.student
    return {
        "public_id": registration.public_id,
        "student_id": student.user_id,
        "student_name": student.user.full_name,
        "admission_number": student.admission_number,
        "programme_name": student.programme.name if student.programme else None,
        "year": student.year,
        "term_name": registration.term.name,
        "status": registration.status,
        "note": registration.note,
        "decided_by_name": (
            registration.decider.full_name if registration.decider else None
        ),
        "decided_at": registration.decided_at,
        "courses": [
            {
                "course_id": course.public_id,
                "code": course.code,
                "name": course.name,
                "lecturer_name": course.lecturer_name,
                "term_name": registration.term.name,
            }
            for course in registration.courses
        ],
        "can_decide": SchoolStudentService.can_decide(access, registration, user),
    }


@router.get("/registration", response_model=RegistrationOptions)
def get_registration_options(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """What the student can choose now."""
    access = _school(db, organization_id, current_user)
    student = _me(db, organization_id, access)
    term = SchoolStudentService.open_term(db, organization_id)
    problem = SchoolStudentService.registration_problem(db, student, term)
    registration = (
        _registrations(db, organization_id)
        .filter(
            SchoolRegistration.student_id == student.id,
            *([SchoolRegistration.term_id == term.id] if term else []),
        )
        .first()
    )
    if problem is None and registration and registration.status != "returned":
        problem = f"Your registration for {term.name} is {registration.status}."
    taken = {
        enrollment.course_id
        for enrollment in SchoolStudentService.taken(
            db, organization_id, student.user_id
        )
    }
    offers = (
        SchoolStudentService.offered(db, student, term)
        if term and student.programme_id
        else []
    )
    return {
        "can_register": problem is None,
        "problem": problem,
        "term": _describe_term(db, term),
        "offered": [
            {**_describe_offer(offer), "already_taken": offer.course_id in taken}
            for offer in offers
        ],
        "registration": _describe_registration(access, registration, current_user),
    }


@router.post(
    "/registration",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_registration(
    organization_id: UUID,
    data: RegistrationInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    student = _me(db, organization_id, access)
    try:
        registration = SchoolStudentService.register(db, student, data.course_ids)
    except ValueError as error:
        db.rollback()
        raise _bad_request(error)
    return _describe_registration(access, registration, current_user)


@router.get("/registrations", response_model=list[RegistrationResponse])
def list_registrations(
    organization_id: UUID,
    box: Literal["waiting", "all"] = "waiting",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """For heads: the registrations of students in their part."""
    access = _school(db, organization_id, current_user)
    if not access.is_leader:
        raise forbidden()
    query = _registrations(db, organization_id)
    if box == "waiting":
        query = query.filter(SchoolRegistration.status == "submitted")
    if not access.org_wide:
        query = query.filter(
            SchoolRegistration.student.has(SchoolStudent.unit_id.in_(access.managed))
        )
    return [
        _describe_registration(access, registration, current_user)
        for registration in query.limit(300)
    ]


def _answer(db, organization_id, registration_id, user, approve, note=None) -> dict:
    access = _school(db, organization_id, user)
    registration = find_record(
        db, SchoolRegistration, organization_id, registration_id, "Registration"
    )
    student = registration.student
    if not access.tree.can_approve(user.public_id, student.unit_id, student.user_id):
        raise _not_found("Registration")
    try:
        SchoolStudentService.decide(db, registration, user, approve, note)
    except PermissionError as error:
        db.rollback()
        raise forbidden(str(error))
    except ValueError as error:
        db.rollback()
        raise _conflict(str(error))
    return _describe_registration(access, registration, user)


@router.post(
    "/registrations/{registration_id}/approve", response_model=RegistrationResponse
)
def approve_registration(
    organization_id: UUID,
    registration_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _answer(db, organization_id, registration_id, current_user, True)


@router.post(
    "/registrations/{registration_id}/return", response_model=RegistrationResponse
)
def return_registration(
    organization_id: UUID,
    registration_id: UUID,
    data: RegistrationNote,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _answer(db, organization_id, registration_id, current_user, False, data.note)


# --- The student's own page -----------------------------------------------------


@router.get("/student-home", response_model=StudentHome)
def get_student_home(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    access = _school(db, organization_id, current_user)
    student = _me(db, organization_id, access)
    term = SchoolStudentService.current_term(db, organization_id)
    enrollments = SchoolStudentService.taken(
        db, organization_id, student.user_id
    ).all()
    current = [
        enrollment
        for enrollment in enrollments
        if term is None
        or enrollment.term_id in (None, term.id)
        # Courses from before the school used semesters stay visible.
        or enrollment.term.starts_on is None
    ]
    today = local_today()
    classes = (
        db.query(SchoolSchedule)
        .join(SchoolCourse, SchoolCourse.id == SchoolSchedule.course_id)
        .filter(
            SchoolSchedule.organization_id == organization_id,
            SchoolSchedule.weekday == today.weekday(),
            my_classes(current_user, today),
        )
        .order_by(SchoolSchedule.start_time)
        .all()
    )
    assignments = (
        db.query(SchoolAssignment)
        .options(joinedload(SchoolAssignment.course))
        .filter(
            SchoolAssignment.organization_id == organization_id,
            SchoolAssignment.course_id.in_([item.course_id for item in enrollments]),
        )
        .order_by(SchoolAssignment.due_at)
        .all()
    )
    mine = {
        submission.assignment_id: submission
        for submission in db.query(SchoolSubmission).filter(
            SchoolSubmission.student_id == student.user_id,
            SchoolSubmission.assignment_id.in_([item.id for item in assignments]),
        )
    }

    def describe(assignment: SchoolAssignment) -> dict:
        return {
            "assignment_id": assignment.public_id,
            "course_id": assignment.course.public_id,
            "course_name": assignment.course.name,
            "title": assignment.title,
            "due_at": assignment.due_at,
        }

    now = datetime.now(timezone.utc)

    def is_past(assignment: SchoolAssignment) -> bool:
        due = assignment.due_at
        return (due if due.tzinfo else due.replace(tzinfo=timezone.utc)) < now

    basic = SchoolStudentService.is_basic(db, organization_id)
    return {
        "student": _describe_student(student, access, basic),
        "term": _describe_term(db, term),
        "courses": [_describe_enrollment(enrollment) for enrollment in current],
        "classes_today": [
            {
                "course_name": item.course_name,
                "room_name": item.room_name,
                "start_time": item.start_time,
                "end_time": item.end_time,
            }
            for item in classes
        ],
        "due": [
            describe(item)
            for item in assignments
            if item.id not in mine and not is_past(item)
        ],
        "feedback": [
            {**describe(item), "grade": mine[item.id].grade, "feedback": mine[item.id].feedback}
            for item in reversed(assignments)
            if item.id in mine
            and (mine[item.id].grade is not None or mine[item.id].feedback)
        ],
    }
