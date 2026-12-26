from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.v1.endpoints import school_assignments
from app.api.v1.endpoints.school_assignments import (
    _course,
    _integrity_report,
    _integrity_report_response,
    _require_course_staff,
    _school_membership,
)
from app.core.roles import Roles
from app.database.session import get_db
from app.models.school_ai_policy import SchoolAiPolicy
from app.models.user import User
from app.schemas.school import SchoolCourseResponse
from app.schemas.school_ai_policy import (
    SchoolAiPolicyResponse,
    SchoolAiPolicyUpdate,
    SchoolCourseAiPolicyUpdate,
)
from app.schemas.school_integrity_report import SchoolIntegrityReportResponse
from app.services import ai_writing_check_service
from app.services.ai_writing_check_service import (
    UNRELIABLE_TOOL_NOTICE,
    AiWritingCheckError,
)
from app.services.school_integrity_service import (
    DocumentExtractionError,
    extract_submission_text,
)

router = APIRouter(
    prefix="/organizations/{organization_public_id}/school",
    tags=["School AI policy"],
)


def _policy(db: Session, organization_id: UUID) -> SchoolAiPolicy | None:
    return (
        db.query(SchoolAiPolicy)
        .filter(SchoolAiPolicy.organization_id == organization_id)
        .first()
    )


def _policy_response(policy: SchoolAiPolicy | None) -> SchoolAiPolicyResponse:
    enabled = policy is not None and policy.ai_writing_check_enabled
    provider = ai_writing_check_service.get_ai_writing_check_provider()
    return SchoolAiPolicyResponse(
        approved_tools=policy.approved_tools if policy else [],
        ai_writing_check_enabled=enabled,
        ai_writing_check_available=enabled and provider is not None,
        ai_writing_check_notice=UNRELIABLE_TOOL_NOTICE,
    )


@router.get("/ai-policy", response_model=SchoolAiPolicyResponse)
def get_ai_policy(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _school_membership(db, organization_public_id, current_user)
    return _policy_response(_policy(db, organization_public_id))


@router.put("/ai-policy", response_model=SchoolAiPolicyResponse)
def update_ai_policy(
    organization_public_id: UUID,
    data: SchoolAiPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _school_membership(db, organization_public_id, current_user)
    if membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only school admins can change the AI policy.",
        )
    policy = _policy(db, organization_public_id)
    if policy is None:
        policy = SchoolAiPolicy(organization_id=organization_public_id)
        db.add(policy)
    policy.approved_tools = data.approved_tools
    policy.ai_writing_check_enabled = data.ai_writing_check_enabled
    policy.updated_by = current_user.public_id
    db.commit()
    db.refresh(policy)
    return _policy_response(policy)


@router.put(
    "/courses/{course_public_id}/ai-policy",
    response_model=SchoolCourseResponse,
)
def update_course_ai_policy(
    organization_public_id: UUID,
    course_public_id: UUID,
    data: SchoolCourseAiPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _school_membership(db, organization_public_id, current_user)
    course = _course(db, organization_public_id, course_public_id)
    _require_course_staff(course, membership, current_user)
    course.ai_policy = data.ai_policy
    course.ai_policy_note = data.ai_policy_note
    db.commit()
    db.refresh(course)
    return course


@router.post(
    "/integrity-reports/{report_public_id}/ai-writing-check",
    response_model=SchoolIntegrityReportResponse,
)
def run_ai_writing_check(
    organization_public_id: UUID,
    report_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = _integrity_report(
        db, organization_public_id, report_public_id, current_user
    )
    policy = _policy(db, organization_public_id)
    provider = ai_writing_check_service.get_ai_writing_check_provider()
    if policy is None or not policy.ai_writing_check_enabled or provider is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The AI-writing check is turned off.",
        )

    try:
        text = extract_submission_text(
            school_assignments.storage.read(report.version.storage_key),
            f".{report.version.storage_key.rsplit('.', 1)[-1]}",
        ).text
    except (OSError, DocumentExtractionError):
        text = ""
    if not text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This file has no readable text to check.",
        )

    try:
        result = provider.check(text)
    except AiWritingCheckError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    report.ai_check_score_percent = result.score_percent
    report.ai_check_provider = result.provider
    report.ai_checked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(report)
    return _integrity_report_response(report)
