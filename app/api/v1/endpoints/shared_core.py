"""Features every organization type has: calendar, announcements, member
messages, dashboard counts, setup checklist, CSV import and audit log."""
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.organization_access import (
    find_record,
    has_role,
    lock_organization,
    require_organization,
)
from app.core.permissions import require_owner
from app.core.rate_limit import invite_create_limiter, user_rate_limit
from app.core.roles import Roles
from app.database.session import get_db
from app.models.activity_log import ActivityLog
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.shared_core import (
    Announcement,
    OrganizationEvent,
    SetupChecklistDismissal,
)
from app.models.user import User
from app.schemas.conversation import ConversationResponse
from app.schemas.shared_core import (
    AnnouncementInput,
    AnnouncementResponse,
    AuditLogPage,
    CalendarItem,
    EventInput,
    EventResponse,
    ImportResult,
    MemberMessageInput,
    MessageRecipient,
    OrganizationDashboard,
    SetupChecklist,
)
from app.services.activity_log_service import ActivityLogService
from app.services.calendar_service import CalendarService
from app.services.conversation_service import ConversationService
from app.services.member_import_service import MAX_BYTES, MemberImportService
from app.services.organization_dashboard_service import OrganizationDashboardService

router = APIRouter(tags=["Shared core"])
ORGANIZATION = "/organizations/{organization_id}"
MAX_CALENDAR_DAYS = 62


# --- Calendar ---------------------------------------------------------------


@router.get("/calendar", response_model=list[CalendarItem])
def get_calendar(
    start: date,
    end: date,
    organization_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if end < start or (end - start).days >= MAX_CALENDAR_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Choose between 1 and {MAX_CALENDAR_DAYS} days.",
        )
    if organization_id is not None:
        require_organization(db, organization_id, current_user)
    return CalendarService.get_items(db, current_user, start, end, organization_id)


@router.get(ORGANIZATION + "/events/{event_id}", response_model=EventResponse)
def get_event(
    organization_id: UUID,
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_organization(db, organization_id, current_user)
    return find_record(db, OrganizationEvent, organization_id, event_id, "Event")


@router.post(
    ORGANIZATION + "/events",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_event(
    organization_id: UUID,
    data: EventInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.MANAGER
    )
    event = OrganizationEvent(
        organization_id=organization.public_id,
        created_by=current_user.public_id,
        **data.model_dump(),
    )
    db.add(event)
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "event_created", "event", event.id,
        f"Added event '{event.title}'",
    )
    return event


@router.put(ORGANIZATION + "/events/{event_id}", response_model=EventResponse)
def update_event(
    organization_id: UUID,
    event_id: UUID,
    data: EventInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.MANAGER
    )
    event = find_record(db, OrganizationEvent, organization_id, event_id, "Event")
    for key, value in data.model_dump().items():
        setattr(event, key, value)
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "event_updated", "event", event.id,
        f"Changed event '{event.title}'",
    )
    return event


@router.delete(
    ORGANIZATION + "/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_event(
    organization_id: UUID,
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.MANAGER
    )
    event = find_record(db, OrganizationEvent, organization_id, event_id, "Event")
    event_number, title = event.id, event.title
    db.delete(event)
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "event_deleted", "event", event_number,
        f"Deleted event '{title}'",
    )


# --- Announcements ----------------------------------------------------------


@router.get(ORGANIZATION + "/announcements", response_model=list[AnnouncementResponse])
def list_announcements(
    organization_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_organization(db, organization_id, current_user)
    return (
        db.query(Announcement)
        .options(joinedload(Announcement.author))
        .filter(Announcement.organization_id == organization_id)
        .order_by(Announcement.created_at.desc(), Announcement.id.desc())
        .limit(limit)
        .all()
    )


@router.post(
    ORGANIZATION + "/announcements",
    response_model=AnnouncementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_announcement(
    organization_id: UUID,
    data: AnnouncementInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    announcement = Announcement(
        organization_id=organization.public_id,
        author_id=current_user.public_id,
        **data.model_dump(),
    )
    db.add(announcement)
    db.flush()
    # In-app only. Emailing a whole school inside one request would be slow.
    db.add_all(
        Notification(
            user_id=user_id,
            title=f"Announcement from {organization.name}"[:255],
            message=announcement.title,
            type="announcement",
            reference_id=str(organization.public_id),
        )
        for (user_id,) in db.query(User.id)
        .join(Membership, Membership.user_id == User.public_id)
        .filter(
            Membership.organization_id == organization.public_id,
            User.id != current_user.id,
        )
    )
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "announcement_created", "announcement",
        announcement.id, f"Posted announcement '{announcement.title}'",
    )
    return announcement


@router.put(
    ORGANIZATION + "/announcements/{announcement_id}",
    response_model=AnnouncementResponse,
)
def update_announcement(
    organization_id: UUID,
    announcement_id: UUID,
    data: AnnouncementInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    announcement = find_record(
        db, Announcement, organization_id, announcement_id, "Announcement"
    )
    announcement.title = data.title
    announcement.body = data.body
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "announcement_updated", "announcement",
        announcement.id, f"Changed announcement '{announcement.title}'",
    )
    return announcement


@router.delete(
    ORGANIZATION + "/announcements/{announcement_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_announcement(
    organization_id: UUID,
    announcement_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    announcement = find_record(
        db, Announcement, organization_id, announcement_id, "Announcement"
    )
    number, title = announcement.id, announcement.title
    db.delete(announcement)
    db.commit()
    ActivityLogService.log(
        db, organization.id, current_user.id, "announcement_deleted", "announcement",
        number, f"Deleted announcement '{title}'",
    )


# --- Messages between members -----------------------------------------------


def _recipients(db: Session, organization: Organization, membership: Membership):
    """Members this person may start a chat with.

    Staff can write to every member. A student can write to the owner, admins
    and the lecturers of their own courses, but not to other students.
    """
    members = (
        db.query(Membership)
        .join(User, Membership.user_id == User.public_id)
        .options(joinedload(Membership.user))
        .filter(
            Membership.organization_id == organization.public_id,
            Membership.user_id != membership.user_id,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
        .order_by(User.full_name)
    )
    if not has_role(membership, Roles.VIEWER):
        lecturers = (
            db.query(SchoolCourse.lecturer_id)
            .join(
                SchoolCourseEnrollment,
                SchoolCourseEnrollment.course_id == SchoolCourse.id,
            )
            .filter(
                SchoolCourse.organization_id == organization.public_id,
                SchoolCourseEnrollment.student_id == membership.user_id,
            )
        )
        members = members.filter(
            Membership.role.in_([Roles.OWNER, Roles.ADMIN])
            | Membership.user_id.in_(lecturers)
        )
    return members


@router.get(
    ORGANIZATION + "/message-recipients", response_model=list[MessageRecipient]
)
def list_message_recipients(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = require_organization(db, organization_id, current_user)
    return [
        {
            "user_id": member.user_id,
            "full_name": member.user.full_name,
            "role": member.role,
        }
        for member in _recipients(db, organization, membership)
    ]


@router.post(
    ORGANIZATION + "/messages",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_member_message(
    organization_id: UUID,
    data: MemberMessageInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = require_organization(db, organization_id, current_user)
    recipient = (
        _recipients(db, organization, membership)
        .filter(Membership.user_id == data.recipient_id)
        .first()
    )
    if recipient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You cannot send a message to this person.",
        )
    # Two first messages at the same moment must not make two chats.
    lock_organization(db, organization.public_id)
    return ConversationService.start_direct_message(
        db,
        current_user,
        recipient.user,
        data.body,
        organization_id=organization.public_id,
    )


# --- Dashboard and setup ----------------------------------------------------


@router.get(ORGANIZATION + "/dashboard", response_model=OrganizationDashboard)
def get_organization_dashboard(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, membership = require_organization(db, organization_id, current_user)
    return OrganizationDashboardService.get_numbers(
        db, organization, membership, current_user
    )


@router.get(ORGANIZATION + "/setup-checklist", response_model=SetupChecklist)
def get_setup_checklist(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    return OrganizationDashboardService.get_setup(db, organization)


@router.post(ORGANIZATION + "/setup-checklist/dismiss", response_model=SetupChecklist)
def dismiss_setup_checklist(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    lock_organization(db, organization.public_id)
    if db.get(SetupChecklistDismissal, organization.public_id) is None:
        db.add(SetupChecklistDismissal(organization_id=organization.public_id))
    db.commit()
    return OrganizationDashboardService.get_setup(db, organization)


# --- CSV import of members --------------------------------------------------


def _import_result(rows: list[dict]) -> dict:
    counts = [row["status"] for row in rows]
    return {
        "ready": counts.count("ready"),
        "invited": counts.count("invited"),
        "errors": counts.count("error"),
        "rows": rows,
    }


def _run_import(db, organization_id, file, current_user, action):
    organization, _ = require_organization(db, organization_id, current_user)
    # Same rule as the Invitations page: only the owner invites members.
    require_owner(organization, current_user)
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="The file is too big. The limit is 256 KB.",
        )
    try:
        return organization, _import_result(action(db, organization, data))
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error


@router.post(
    ORGANIZATION + "/member-import/preview",
    response_model=ImportResult,
    dependencies=[Depends(user_rate_limit(invite_create_limiter))],
)
def preview_member_import(
    organization_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _run_import(
        db, organization_id, file, current_user, MemberImportService.preview
    )[1]


@router.post(
    ORGANIZATION + "/member-import",
    response_model=ImportResult,
    dependencies=[Depends(user_rate_limit(invite_create_limiter))],
)
def import_members(
    organization_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, result = _run_import(
        db,
        organization_id,
        file,
        current_user,
        lambda *args: MemberImportService.run(*args, current_user),
    )
    if result["invited"]:
        ActivityLogService.log(
            db, organization.id, current_user.id, "members_imported", "organization",
            organization.id, f"Invited {result['invited']} people from a CSV file",
        )
    return result


# --- Audit log --------------------------------------------------------------


@router.get(ORGANIZATION + "/audit-log", response_model=AuditLogPage)
def get_audit_log(
    organization_id: UUID,
    action: str | None = Query(default=None, max_length=100),
    user_id: UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = require_organization(
        db, organization_id, current_user, Roles.ADMIN
    )
    everything = db.query(ActivityLog).filter(
        ActivityLog.organization_id == organization.id
    )
    logs = everything
    if action:
        logs = logs.filter(ActivityLog.action == action)
    if user_id is not None:
        logs = logs.filter(ActivityLog.user.has(User.public_id == user_id))
    if since is not None:
        logs = logs.filter(ActivityLog.created_at >= since)
    if until is not None:
        logs = logs.filter(ActivityLog.created_at < until)
    return {
        "total": logs.count(),
        "actions": sorted(
            name for (name,) in everything.with_entities(ActivityLog.action).distinct()
        ),
        "items": [
            {
                "public_id": log.public_id,
                "action": log.action,
                "target_type": log.target_type,
                "description": log.description or "",
                "user_id": log.user_public_id,
                "user_name": log.user.full_name if log.user else "Deleted account",
                "created_at": log.created_at,
            }
            for log in logs.options(joinedload(ActivityLog.user))
            .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
            .offset(offset)
            .limit(limit)
        ],
    }
