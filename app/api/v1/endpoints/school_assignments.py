import mimetypes
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.config.settings import settings
from app.core.roles import Roles
from app.database.session import get_db
from app.models.membership import Membership
from app.models.school_assignment import (
    SchoolAssignment,
    SchoolSubmission,
    SchoolSubmissionVersion,
)
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.school_integrity_report import SchoolIntegrityReport
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.school_ai_policy import StudentAiDeclaration
from app.schemas.school_assignment import (
    SchoolAssignmentCreate,
    SchoolAssignmentListItem,
    SchoolAssignmentResponse,
    SchoolSubmissionFeedback,
    SchoolSubmissionListItem,
    SchoolSubmissionResponse,
    SchoolSubmissionVersionResponse,
)
from app.schemas.school_integrity_report import (
    SchoolIntegrityReportResponse,
    SchoolIntegrityReportReview,
)
from app.services.ai_writing_check_service import UNRELIABLE_TOOL_NOTICE
from app.services.file_storage import LocalFileStorage
from app.services.notification_service import NotificationService
from app.services.school_integrity_service import analyze_submission

router = APIRouter(
    prefix="/organizations/{organization_public_id}/school",
    tags=["School assignments"],
)

# A small DOCX can unpack to gigabytes, so limit the unpacked size too.
MAX_UNPACKED_DOCX_BYTES = 200 * 1024 * 1024

storage = LocalFileStorage(
    Path(__file__).resolve().parents[4] / settings.SCHOOL_UPLOAD_DIR
)


def _school_membership(
    db: Session,
    organization_id: UUID,
    user: User,
) -> Membership:
    organization = OrganizationRepository.get_by_public_id(db, organization_id)
    if organization is None or organization.organization_type != "school":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School organization not found.",
        )
    membership = MembershipRepository.get_by_user_and_organization(
        db, user.public_id, organization.public_id
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this school.",
        )
    return membership


def _course(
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


def _assignment(
    db: Session,
    organization_id: UUID,
    assignment_id: UUID,
) -> SchoolAssignment:
    assignment = (
        db.query(SchoolAssignment)
        .options(
            joinedload(SchoolAssignment.course),
            joinedload(SchoolAssignment.submissions).joinedload(
                SchoolSubmission.versions
            ),
        )
        .filter(
            SchoolAssignment.public_id == assignment_id,
            SchoolAssignment.organization_id == organization_id,
        )
        .first()
    )
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )
    return assignment


def _is_enrolled(db: Session, course_id: int, student_id: UUID) -> bool:
    return (
        db.query(SchoolCourseEnrollment.id)
        .filter(
            SchoolCourseEnrollment.course_id == course_id,
            SchoolCourseEnrollment.student_id == student_id,
        )
        .first()
        is not None
    )


def _require_course_staff(
    course: SchoolCourse,
    membership: Membership,
    user: User,
) -> None:
    if membership.role in {Roles.OWNER, Roles.ADMIN}:
        return
    if membership.role != Roles.STUDENT and course.lecturer_id == user.public_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only this course's lecturer or a school admin can manage assignments.",
    )


def _require_assignment_access(
    db: Session,
    assignment: SchoolAssignment,
    user: User,
) -> Membership:
    membership = _school_membership(db, assignment.organization_id, user)
    if membership.role == Roles.STUDENT:
        if not _is_enrolled(db, assignment.course_id, user.public_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not enrolled in this course.",
            )
    else:
        _require_course_staff(assignment.course, membership, user)
    return membership


def _submission_status(
    submitted_at: datetime | None,
    due_at: datetime,
) -> Literal["submitted", "late", "missing"]:
    if submitted_at is None:
        return "missing"
    if submitted_at.tzinfo is None:
        submitted_at = submitted_at.replace(tzinfo=timezone.utc)
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=timezone.utc)
    return "late" if submitted_at > due_at else "submitted"


def _validate_file(filename: str, data: bytes, allowed_types: list[str]) -> str:
    normalized_name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    extension = Path(normalized_name).suffix.lower()
    if extension not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="This file type is not allowed for the assignment.",
        )

    is_valid = False
    if extension == ".pdf":
        is_valid = data.startswith(b"%PDF-")
    elif extension == ".docx":
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                unpacked_size = sum(item.file_size for item in archive.infolist())
                if unpacked_size > MAX_UNPACKED_DOCX_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="The uploaded document is too large when unpacked.",
                    )
                names = set(archive.namelist())
                is_valid = (
                    "[Content_Types].xml" in names
                    and "word/document.xml" in names
                )
        except zipfile.BadZipFile:
            is_valid = False
    elif extension == ".txt":
        try:
            data.decode("utf-8")
            is_valid = b"\x00" not in data
        except UnicodeDecodeError:
            is_valid = False

    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file content does not match its file type.",
        )
    return extension


def _original_filename(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(character for character in basename if character.isprintable())
    return cleaned[:255] or "submission"


def _submission_response(
    submission: SchoolSubmission,
) -> SchoolSubmissionResponse:
    return SchoolSubmissionResponse(
        public_id=submission.public_id,
        assignment_id=submission.assignment.public_id,
        student_id=submission.student_id,
        student_name=submission.student.full_name,
        student_email=submission.student.email,
        submitted_at=submission.submitted_at,
        submission_status=_submission_status(
            submission.submitted_at,
            submission.assignment.due_at,
        ),
        grade=submission.grade,
        feedback=submission.feedback,
        versions=submission.versions,
    )


def _integrity_report_response(
    report: SchoolIntegrityReport,
) -> SchoolIntegrityReportResponse:
    return SchoolIntegrityReportResponse(
        public_id=report.public_id,
        submission_id=report.submission.public_id,
        submission_version_id=report.version.public_id,
        assignment_id=report.assignment.public_id,
        student_id=report.submission.student_id,
        student_name=report.submission.student.full_name,
        version_number=report.version.version_number,
        original_filename=report.version.original_filename,
        similarity_percent=report.similarity_percent,
        matching_scope=report.matching_scope,
        matching_passages=report.matching_passages,
        analysis_status=report.analysis_status,
        analysis_note=report.analysis_note,
        ai_check_score_percent=report.ai_check_score_percent,
        ai_check_provider=report.ai_check_provider,
        ai_checked_at=report.ai_checked_at,
        ai_check_notice=UNRELIABLE_TOOL_NOTICE,
        review_status=report.review_status,
        review_note=report.review_note,
        reviewed_by=report.reviewed_by,
        reviewed_at=report.reviewed_at,
        created_at=report.created_at,
    )


def _integrity_report(
    db: Session,
    organization_public_id: UUID,
    report_public_id: UUID,
    current_user: User,
) -> SchoolIntegrityReport:
    """Load a report, or reject anyone who is not staff for its course."""
    report = (
        db.query(SchoolIntegrityReport)
        .options(
            joinedload(SchoolIntegrityReport.assignment).joinedload(
                SchoolAssignment.course
            ),
            joinedload(SchoolIntegrityReport.submission).joinedload(
                SchoolSubmission.student
            ),
            joinedload(SchoolIntegrityReport.version),
        )
        .filter(
            SchoolIntegrityReport.public_id == report_public_id,
            SchoolIntegrityReport.organization_id == organization_public_id,
        )
        .first()
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Integrity report not found.",
        )
    membership = _require_assignment_access(
        db,
        report.assignment,
        current_user,
    )
    if membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students cannot use integrity reports.",
        )
    return report


def _ai_declaration(
    ai_used: bool = Form(...),
    ai_tools_used: list[str] = Form(default=[]),
    ai_usage_note: str | None = Form(default=None),
) -> StudentAiDeclaration:
    try:
        declaration = StudentAiDeclaration(
            ai_used=ai_used,
            ai_tools_used=ai_tools_used,
            ai_usage_note=(ai_usage_note or "").strip() or None,
        )
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The AI declaration is not valid.",
        ) from error
    described = declaration.ai_tools_used or declaration.ai_usage_note
    if declaration.ai_used and not described:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Name the AI tools you used or describe how you used them.",
        )
    if not declaration.ai_used and described:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="You listed AI tools but said you did not use AI.",
        )
    return declaration


@router.post(
    "/courses/{course_public_id}/assignments",
    response_model=SchoolAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_assignment(
    organization_public_id: UUID,
    course_public_id: UUID,
    data: SchoolAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _school_membership(db, organization_public_id, current_user)
    course = _course(db, organization_public_id, course_public_id)
    _require_course_staff(course, membership, current_user)
    assignment = SchoolAssignment(
        organization_id=organization_public_id,
        course_id=course.id,
        created_by=current_user.public_id,
        title=data.title,
        instructions=data.instructions,
        due_at=data.due_at,
        allowed_file_types=data.allowed_file_types,
        max_file_size_bytes=data.max_file_size_bytes,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    enrollments = (
        db.query(SchoolCourseEnrollment)
        .filter(SchoolCourseEnrollment.course_id == course.id)
        .all()
    )
    for enrollment in enrollments:
        student = (
            db.query(User)
            .filter(User.public_id == enrollment.student_id)
            .first()
        )
        if student is not None:
            NotificationService.create(
                db,
                student,
                title=f"New assignment: {assignment.title}",
                message=(
                    f"{assignment.title} for {course.name} is due "
                    f"{assignment.due_at.isoformat()}."
                ),
                type="school_assignment",
                reference_id=str(assignment.public_id),
            )
    return assignment


@router.get(
    "/courses/{course_public_id}/assignments",
    response_model=list[SchoolAssignmentListItem],
)
def list_assignments(
    organization_public_id: UUID,
    course_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _school_membership(db, organization_public_id, current_user)
    course = _course(db, organization_public_id, course_public_id)
    if membership.role == Roles.STUDENT:
        if not _is_enrolled(db, course.id, current_user.public_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not enrolled in this course.",
            )
    else:
        _require_course_staff(course, membership, current_user)

    assignments = (
        db.query(SchoolAssignment)
        .options(
            joinedload(SchoolAssignment.course),
            joinedload(SchoolAssignment.submissions).joinedload(SchoolSubmission.student),
        )
        .filter(
            SchoolAssignment.organization_id == organization_public_id,
            SchoolAssignment.course_id == course.id,
        )
        .order_by(SchoolAssignment.due_at)
        .all()
    )
    results = []
    for assignment in assignments:
        item = SchoolAssignmentListItem.model_validate(assignment)
        if membership.role == Roles.STUDENT:
            submission = next(
                (
                    item
                    for item in assignment.submissions
                    if item.student_id == current_user.public_id
                ),
                None,
            )
            item = item.model_copy(
                update={
                    "submission_status": _submission_status(
                        submission.submitted_at if submission else None,
                        assignment.due_at,
                    ),
                    "submitted_at": (
                        submission.submitted_at if submission else None
                    ),
                }
            )
        else:
            item = item.model_copy(
                update={"submission_status": None, "submitted_at": None}
            )
        results.append(item)
    return results


@router.get(
    "/assignments/{assignment_public_id}/my-submission",
    response_model=SchoolSubmissionResponse | None,
)
def get_my_submission(
    organization_public_id: UUID,
    assignment_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assignment = _assignment(db, organization_public_id, assignment_public_id)
    membership = _require_assignment_access(db, assignment, current_user)
    if membership.role != Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is only available to students.",
        )
    submission = (
        db.query(SchoolSubmission)
        .options(
            joinedload(SchoolSubmission.assignment),
            joinedload(SchoolSubmission.student),
            joinedload(SchoolSubmission.versions),
        )
        .filter(
            SchoolSubmission.assignment_id == assignment.id,
            SchoolSubmission.student_id == current_user.public_id,
        )
        .first()
    )
    return _submission_response(submission) if submission is not None else None


@router.post(
    "/assignments/{assignment_public_id}/submissions",
    response_model=SchoolSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_assignment(
    organization_public_id: UUID,
    assignment_public_id: UUID,
    file: UploadFile = File(...),
    declaration: StudentAiDeclaration = Depends(_ai_declaration),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assignment = _assignment(db, organization_public_id, assignment_public_id)
    membership = _require_assignment_access(db, assignment, current_user)
    if membership.role != Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only enrolled students can submit this assignment.",
        )
    if file.filename is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A filename is required.",
        )
    data = file.file.read(assignment.max_file_size_bytes + 1)
    if len(data) > assignment.max_file_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="The uploaded file exceeds the assignment size limit.",
        )
    extension = _validate_file(
        file.filename,
        data,
        assignment.allowed_file_types,
    )

    submission = (
        db.query(SchoolSubmission)
        .filter(
            SchoolSubmission.assignment_id == assignment.id,
            SchoolSubmission.student_id == current_user.public_id,
        )
        .with_for_update()
        .first()
    )
    now = datetime.now(timezone.utc)
    if submission is not None:
        due_at = assignment.due_at
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=timezone.utc)
        if now > due_at:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Resubmissions are closed after the due date.",
            )
    else:
        submission = SchoolSubmission(
            assignment_id=assignment.id,
            student_id=current_user.public_id,
            submitted_at=now,
        )
        db.add(submission)
        db.flush()

    analysis = analyze_submission(
        db,
        assignment,
        current_user.public_id,
        now,
        data,
        extension,
        storage,
    )
    storage_key = storage.save(data, extension)
    version_number = len(submission.versions) + 1
    version = SchoolSubmissionVersion(
        submission_id=submission.id,
        version_number=version_number,
        storage_key=storage_key,
        original_filename=_original_filename(file.filename),
        content_type=mimetypes.guess_type(file.filename)[0]
        or "application/octet-stream",
        file_size_bytes=len(data),
        ai_used=declaration.ai_used,
        ai_tools_used=declaration.ai_tools_used,
        ai_usage_note=declaration.ai_usage_note,
        ai_policy_at_submission=assignment.course.ai_policy,
        uploaded_at=now,
    )
    submission.submitted_at = now
    db.add(version)
    try:
        db.flush()
        db.add(
            SchoolIntegrityReport(
                organization_id=assignment.organization_id,
                assignment_id=assignment.id,
                submission_id=submission.id,
                submission_version_id=version.id,
                similarity_percent=analysis.similarity_percent,
                matching_scope=analysis.matching_scope,
                matching_passages=analysis.matching_passages,
                analysis_status=analysis.analysis_status,
                analysis_note=analysis.analysis_note,
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        storage.delete(storage_key)
        raise
    db.refresh(submission)
    submission = (
        db.query(SchoolSubmission)
        .options(
            joinedload(SchoolSubmission.assignment),
            joinedload(SchoolSubmission.student),
            joinedload(SchoolSubmission.versions),
        )
        .filter(SchoolSubmission.id == submission.id)
        .first()
    )
    NotificationService.create(
        db,
        current_user,
        title="Assignment submission received",
        message=f"Your submission for '{assignment.title}' was received.",
        type="school_submission_receipt",
        reference_id=str(assignment.public_id),
    )
    return _submission_response(submission)


@router.get(
    "/assignments/{assignment_public_id}/integrity-reports",
    response_model=list[SchoolIntegrityReportResponse],
)
def list_integrity_reports(
    organization_public_id: UUID,
    assignment_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assignment = _assignment(db, organization_public_id, assignment_public_id)
    membership = _require_assignment_access(db, assignment, current_user)
    if membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students cannot view integrity reports.",
        )
    reports = (
        db.query(SchoolIntegrityReport)
        .options(
            joinedload(SchoolIntegrityReport.assignment),
            joinedload(SchoolIntegrityReport.submission).joinedload(
                SchoolSubmission.student
            ),
            joinedload(SchoolIntegrityReport.version),
        )
        .filter(
            SchoolIntegrityReport.organization_id == organization_public_id,
            SchoolIntegrityReport.assignment_id == assignment.id,
        )
        .order_by(SchoolIntegrityReport.created_at.desc())
        .all()
    )
    return [_integrity_report_response(report) for report in reports]


@router.patch(
    "/integrity-reports/{report_public_id}",
    response_model=SchoolIntegrityReportResponse,
)
def review_integrity_report(
    organization_public_id: UUID,
    report_public_id: UUID,
    data: SchoolIntegrityReportReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = _integrity_report(
        db, organization_public_id, report_public_id, current_user
    )
    report.review_status = data.review_status
    report.review_note = data.review_note
    report.reviewed_by = current_user.public_id
    report.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(report)
    return _integrity_report_response(report)


@router.get(
    "/assignments/{assignment_public_id}/submissions",
    response_model=list[SchoolSubmissionListItem],
)
def list_submissions(
    organization_public_id: UUID,
    assignment_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assignment = _assignment(db, organization_public_id, assignment_public_id)
    membership = _require_assignment_access(db, assignment, current_user)
    if membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students cannot view the course submission list.",
        )
    enrollments = (
        db.query(SchoolCourseEnrollment)
        .options(joinedload(SchoolCourseEnrollment.course))
        .filter(SchoolCourseEnrollment.course_id == assignment.course_id)
        .all()
    )
    submissions = (
        db.query(SchoolSubmission)
        .options(
            joinedload(SchoolSubmission.assignment),
            joinedload(SchoolSubmission.student),
            joinedload(SchoolSubmission.versions),
        )
        .filter(SchoolSubmission.assignment_id == assignment.id)
        .all()
    )
    by_student = {submission.student_id: submission for submission in submissions}
    results = []
    for enrollment in enrollments:
        student = (
            db.query(User)
            .filter(User.public_id == enrollment.student_id)
            .first()
        )
        if student is None:
            continue
        submission = by_student.get(student.public_id)
        latest_version = submission.versions[-1] if submission else None
        results.append(
            SchoolSubmissionListItem(
                submission_id=submission.public_id if submission else None,
                student_id=student.public_id,
                student_name=student.full_name,
                student_email=student.email,
                submission_status=_submission_status(
                    submission.submitted_at if submission else None,
                    assignment.due_at,
                ),
                submitted_at=submission.submitted_at if submission else None,
                latest_version=(
                    SchoolSubmissionVersionResponse.model_validate(latest_version)
                    if latest_version
                    else None
                ),
            )
        )
    return results


@router.get("/submissions/{submission_public_id}/versions/{version_public_id}/file")
def download_submission_version(
    organization_public_id: UUID,
    submission_public_id: UUID,
    version_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    submission = (
        db.query(SchoolSubmission)
        .options(
            joinedload(SchoolSubmission.assignment).joinedload(
                SchoolAssignment.course
            )
        )
        .join(SchoolAssignment)
        .filter(
            SchoolSubmission.public_id == submission_public_id,
            SchoolAssignment.organization_id == organization_public_id,
        )
        .first()
    )
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )
    membership = _require_assignment_access(
        db,
        submission.assignment,
        current_user,
    )
    if membership.role == Roles.STUDENT and submission.student_id != current_user.public_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only download your own submission files.",
        )
    version = (
        db.query(SchoolSubmissionVersion)
        .filter(
            SchoolSubmissionVersion.public_id == version_public_id,
            SchoolSubmissionVersion.submission_id == submission.id,
        )
        .first()
    )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission file version not found.",
        )
    path = storage.resolve(version.storage_key)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission file is unavailable.",
        )
    return FileResponse(
        path,
        media_type=version.content_type,
        filename=version.original_filename,
    )


@router.patch(
    "/submissions/{submission_public_id}/feedback",
    response_model=SchoolSubmissionResponse,
)
def update_submission_feedback(
    organization_public_id: UUID,
    submission_public_id: UUID,
    data: SchoolSubmissionFeedback,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    submission = (
        db.query(SchoolSubmission)
        .options(
            joinedload(SchoolSubmission.assignment).joinedload(
                SchoolAssignment.course
            ),
            joinedload(SchoolSubmission.student),
            joinedload(SchoolSubmission.versions),
        )
        .join(SchoolAssignment)
        .filter(
            SchoolSubmission.public_id == submission_public_id,
            SchoolAssignment.organization_id == organization_public_id,
        )
        .first()
    )
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )
    membership = _require_assignment_access(
        db,
        submission.assignment,
        current_user,
    )
    if membership.role == Roles.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students cannot grade or provide feedback.",
        )
    feedback_changed = (
        submission.feedback != data.feedback
        or submission.grade != data.grade
    )
    submission.feedback = data.feedback
    submission.grade = data.grade
    db.commit()
    db.refresh(submission)
    if feedback_changed and (
        data.feedback is not None or data.grade is not None
    ):
        NotificationService.create(
            db,
            submission.student,
            title="Assignment feedback updated",
            message=(
                f"Feedback or a grade was updated for "
                f"'{submission.assignment.title}'."
            ),
            type="school_submission_feedback",
            reference_id=str(submission.assignment.public_id),
        )
    return _submission_response(submission)
