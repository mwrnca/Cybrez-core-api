"""Create non-destructive, local-only CYBREZ demo data."""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from typing import Iterable

from dotenv import dotenv_values
from sqlalchemy import func
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.core.roles import Roles
from app.core.security import verify_password
from app.database.base import Base
from app.database.database import SessionLocal
from app.models import (
    ActivityLog,
    Comment,
    Conversation,
    DirectMessage,
    Invitation,
    Membership,
    Notification,
    NotificationDeliveryLog,
    NotificationPreference,
    Organization,
    OrganizationUnit,
    OrganizationUnitMembership,
    Persona,
    Project,
    RefreshSession,
    SchoolCourse,
    SchoolCourseEnrollment,
    SchoolAssignment,
    SchoolEvent,
    SchoolRoom,
    SchoolSchedule,
    SchoolSubmission,
    SchoolSubmissionVersion,
    ServiceOffering,
    Task,
    User,
)
from app.models.hotel import HotelBooking, HotelOrder, HotelRoom, HotelRoomType
from app.models.restaurant import (
    MenuItem,
    RestaurantOrder,
    RestaurantOrderLine,
    RestaurantTable,
)
from app.services.hotel_service import guest_settings
from app.services.restaurant_service import own_restaurant
from app.models.logistics import (
    Delivery,
    DeliveryNote,
    LogisticsDriver,
    LogisticsVehicle,
)
from app.models.school_student import (
    SchoolProgramme,
    SchoolProgrammeCourse,
    SchoolTerm,
)
from app.models.shared_core import Announcement, OrganizationEvent
from app.models.enums import (
    OrganizationType,
    PersonaType,
    TaskPriority,
    TaskStatus,
    UserRole,
)
from app.schemas.comment import CommentCreate
from app.schemas.invitation import InvitationCreate
from app.schemas.organization import OrganizationCreate
from app.schemas.organization_unit import OrganizationUnitSetupItem
from app.schemas.persona import PersonaCreate
from app.schemas.project import (
    ProjectCompleteRequest,
    ProjectCreate,
    ProjectWorkspaceSnapshotEntry,
)
from app.schemas.service_offering import ServiceOfferingCreate
from app.schemas.staff_request import StaffRequestCreate
from app.schemas.task import TaskCreate
from app.services.activity_log_service import ActivityLogService
from app.services.auth_service import AuthService
from app.services.comment_service import CommentService
from app.services.conversation_service import ConversationService
from app.services.file_storage import LocalFileStorage
from app.services.invitation_service import InvitationService
from app.services.membership_service import MembershipService
from app.services.notification_service import NotificationService
from app.services.organization_service import OrganizationService
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)
from app.services.organization_unit_service import OrganizationUnitService
from app.services.persona_service import PersonaService
from app.services.project_service import ProjectService
from app.services.school_student_service import SchoolStudentService, local_today
from app.services.service_offering_service import ServiceOfferingService
from app.services.staff_request_service import StaffRequestService
from app.services.task_service import TaskService
from app.schemas.user import UserCreate


DEMO_PASSWORD = "CybrezDemo!2026"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_PRODUCTION_MODES = {"prod", "production", "staging", "stage"}
_LOCAL_MODES = {"dev", "development", "local", "test"}
_MODE_KEYS = (
    "APP_ENV",
    "ENVIRONMENT",
    "ENV",
    "NODE_ENV",
    "DEPLOY_ENV",
    "DEPLOYMENT_ENV",
)

_FIRST_NAMES = (
    "Amani",
    "Neema",
    "Baraka",
    "Nia",
    "Zuri",
    "Imani",
    "Kito",
    "Taji",
    "Pendo",
    "Jengo",
)
_SURNAMES = ("Kamau", "Wanjiru", "Kiptoo", "Otieno", "Mwangi")
_USER_ROLE_CYCLE = tuple(role.value for role in UserRole)
_MEMBERSHIP_ROLE_CYCLE = (
    Roles.ADMIN,
    Roles.MANAGER,
    Roles.EMPLOYEE,
    Roles.VIEWER,
)

ORGANIZATION_SPECS = (
    {
        "key": "school_nairobi",
        "name": "CYBREZ Demo School Nairobi",
        "type": OrganizationType.SCHOOL.value,
        "owner": 1,
        "members": tuple(range(2, 37)),
        "description": "A fictional Nairobi school workspace for timetable and shared-core testing.",
        "directory_visible": True,
    },
    {
        "key": "school_mombasa",
        "name": "CYBREZ Demo School Mombasa",
        "type": OrganizationType.SCHOOL.value,
        "owner": 6,
        "members": (2, 4, 14, 15, 16),
        "description": "A fictional coastal school workspace with no timetable records.",
        "directory_visible": False,
    },
    {
        "key": "school_kisumu_empty",
        "name": "CYBREZ Demo School Kisumu Empty",
        "type": OrganizationType.SCHOOL.value,
        "owner": 7,
        "members": (3, 5, 17, 18, 19),
        "description": "An intentionally empty school workspace for empty-state testing.",
        "directory_visible": False,
    },
    {
        "key": "university",
        "name": "CYBREZ Demo University",
        "type": OrganizationType.SCHOOL.value,
        "owner": 14,
        "members": (15, 16, 17, 18, 19, 20, 21, 23, 40, 41, 42, 43),
        "description": "A fictional university with schools, a Registry and students who register for courses.",
        "directory_visible": True,
    },
    {
        "key": "hotel_nairobi",
        "name": "CYBREZ Demo Hotel Nairobi",
        "type": OrganizationType.HOTEL.value,
        "owner": 8,
        "members": (1, 4, 5, 6, 20, 21, 22, 23, 24),
        "description": "A fictional Nairobi hotel using CYBREZ shared organization features.",
        "directory_visible": True,
    },
    {
        "key": "hotel_mombasa",
        "name": "CYBREZ Demo Hotel Mombasa",
        "type": OrganizationType.HOTEL.value,
        "owner": 9,
        "members": (2, 5, 7, 25, 26, 27, 28, 29),
        "description": "A fictional Mombasa hotel using CYBREZ shared organization features.",
        "directory_visible": False,
    },
    {
        "key": "restaurant_nairobi",
        "name": "CYBREZ Demo Restaurant Nairobi",
        "type": OrganizationType.RESTAURANT.value,
        "owner": 8,
        "members": (12, 13, 44, 45),
        "description": "A fictional restaurant where guests order with a QR code. It also cooks for the Nairobi hotel.",
        "directory_visible": True,
    },
    {
        "key": "logistics_nairobi",
        "name": "CYBREZ Demo Logistics Nairobi",
        "type": OrganizationType.LOGISTICS.value,
        "owner": 10,
        "members": (2, 3, 4, 6, 8, 25, 29, 30, 31, 32, 33, 34),
        "description": "A fictional Nairobi logistics workspace using shared projects and tasks.",
        "directory_visible": True,
    },
    {
        "key": "logistics_mombasa",
        "name": "CYBREZ Demo Logistics Mombasa",
        "type": OrganizationType.LOGISTICS.value,
        "owner": 11,
        "members": (1, 7, 9, 35, 36, 37, 38, 39),
        "description": "A fictional Mombasa logistics workspace using shared projects and tasks.",
        "directory_visible": False,
    },
    {
        "key": "general_nairobi",
        "name": "CYBREZ Demo General Nairobi",
        "type": OrganizationType.GENERAL.value,
        "owner": 12,
        "members": (2, 4, 8, 10, 40, 41, 42, 43, 44),
        "description": "A fictional general-purpose Nairobi workspace.",
        "directory_visible": True,
    },
    {
        "key": "general_nakuru",
        "name": "CYBREZ Demo General Nakuru",
        "type": OrganizationType.GENERAL.value,
        "owner": 13,
        "members": (5, 6, 9, 11, 45, 46, 47, 48, 49, 50),
        "description": "A fictional general-purpose workspace with an intentionally empty project.",
        "directory_visible": False,
    },
)

_MAIN_SCHOOL_ROLES = {
    1: Roles.OWNER,
    2: Roles.ADMIN,
    3: Roles.MANAGER,
    4: Roles.EMPLOYEE,
    5: Roles.VIEWER,
    36: Roles.STUDENT,
}

# People who lead a department are employees of the organization.
_UNIVERSITY_ROLES = {
    14: Roles.OWNER,
    15: Roles.EMPLOYEE,  # Dean of Law
    16: Roles.EMPLOYEE,  # Head of Public Law
    17: Roles.EMPLOYEE,  # Law lecturer
    18: Roles.EMPLOYEE,  # Dean of Business
    19: Roles.EMPLOYEE,  # Business lecturer
    20: Roles.EMPLOYEE,  # Registrar
    21: Roles.ADMIN,
    23: Roles.EMPLOYEE,  # not in a department yet
    40: Roles.STUDENT,
    41: Roles.STUDENT,
    42: Roles.STUDENT,
    43: Roles.STUDENT,
}

_DEMO_INVITATIONS = {
    48: {"status": "accepted", "role": Roles.EMPLOYEE},
    49: {"status": "pending", "role": Roles.VIEWER},
    50: {"status": "expired", "role": Roles.VIEWER},
}


_RESTAURANT_ROLES = {
    12: Roles.MANAGER,
    13: Roles.EMPLOYEE,
    44: Roles.EMPLOYEE,
    45: Roles.VIEWER,
}


def _membership_role(organization_key: str, account_index: int, owner_index: int) -> str:
    if account_index == owner_index:
        return Roles.OWNER
    if organization_key == "school_nairobi" and account_index in _MAIN_SCHOOL_ROLES:
        return _MAIN_SCHOOL_ROLES[account_index]
    if organization_key == "university":
        return _UNIVERSITY_ROLES[account_index]
    if organization_key == "restaurant_nairobi":
        return _RESTAURANT_ROLES[account_index]
    return _MEMBERSHIP_ROLE_CYCLE[(account_index + len(organization_key)) % len(_MEMBERSHIP_ROLE_CYCLE)]


def build_account_manifest() -> list[dict[str, object]]:
    """Return the single source of truth for seeded accounts and documentation."""
    manifest = []
    for index in range(1, 51):
        first_name = _FIRST_NAMES[(index - 1) // len(_SURNAMES)]
        surname = _SURNAMES[(index - 1) % len(_SURNAMES)]
        memberships = []
        for organization in ORGANIZATION_SPECS:
            owner_index = int(organization["owner"])
            member_indices = set(organization["members"])
            if index == owner_index or index in member_indices:
                memberships.append(
                    {
                        "organization_key": organization["key"],
                        "organization_name": organization["name"],
                        "role": _membership_role(
                            str(organization["key"]),
                            index,
                            owner_index,
                        ),
                    }
                )

        invitation = _DEMO_INVITATIONS.get(index)
        if invitation and invitation["status"] == "accepted":
            school = next(
                item for item in ORGANIZATION_SPECS if item["key"] == "school_nairobi"
            )
            memberships.append(
                {
                    "organization_key": school["key"],
                    "organization_name": school["name"],
                    "role": invitation["role"],
                }
            )

        primary_role = next(
            (
                str(item["role"])
                for item in memberships
                if item["organization_key"] == "school_nairobi"
            ),
            None,
        )
        if index == 1:
            purpose = "Test owner controls, organization setup, school resources, and email stub preferences."
        elif index == 2:
            purpose = "Test admin management, member roles, projects, and school resources."
        elif index == 3:
            purpose = "Test manager task assignment, review, organization units, and read access."
        elif index == 4:
            purpose = "Test employee task work, My Day reminders, push stub preferences, and lecturer timetable visibility."
        elif index == 5:
            purpose = "Test viewer read-only access and an empty personal timetable."
        elif index == 14:
            purpose = "Test the owner of CYBREZ Demo University: departments, heads and people without a department."
        elif index == 15:
            purpose = "Test the Dean of Law: a task to approve, one to allocate, a purchase request and a course registration."
        elif index == 16:
            purpose = "Test the Head of Public Law: a lecturer's leave request waits for an answer."
        elif index == 17:
            purpose = "Test a law lecturer: own tasks, own courses and a request that is waiting."
        elif index == 18:
            purpose = "Test the Dean of Business, who has no power over the School of Law."
        elif index == 20:
            purpose = "Test the Registrar: admit students, complete a record and set semesters."
        elif index == 40:
            purpose = "Test a law student whose registration waits for approval."
        elif index == 41:
            purpose = "Test a law student with courses, classes today and a semester."
        elif index == 42:
            purpose = "Test a law student who can register for courses now."
        elif index == 43:
            purpose = "Test a student whose record is still to be completed."
        elif index == 8:
            purpose = "Test the owner of a hotel and of the restaurant that cooks for its rooms."
        elif index == 13:
            purpose = "Test the head chef: the kitchen screen and the menu."
        elif index == 44:
            purpose = "Test a cook in the kitchen department."
        elif index == 21:
            purpose = "Test an admin of the university and the head of Front Office in the Nairobi hotel."
        elif index == 25:
            purpose = "Test the head of Dispatch in the Nairobi logistics company."
        elif index == 29:
            purpose = "Test the head of Fleet in the Nairobi logistics company."
        elif index == 36:
            purpose = "Test student courses, timetable, and private assignment submissions."
        elif index == 48:
            purpose = "Test an accepted invitation and the resulting school membership."
        elif index == 49:
            purpose = "Test the pending school invitation and accept it from notifications."
        elif index == 50:
            purpose = "Test an expired school invitation and its rejection message."
        elif primary_role:
            purpose = f"Test the {primary_role} school role and cross-organization membership."
        else:
            purpose = "Test shared-core access, account role, and organization privacy."

        manifest.append(
            {
                "index": index,
                "email": f"demo.user{index:02d}@example.com",
                "password": DEMO_PASSWORD,
                "full_name": f"{first_name} {surname}",
                "user_role": _USER_ROLE_CYCLE[(index - 1) % len(_USER_ROLE_CYCLE)],
                "memberships": memberships,
                "purpose": purpose,
            }
        )
    return manifest


ACCOUNT_MANIFEST = build_account_manifest()


def validate_seed_target(
    database_url: str,
    debug: bool,
    environment_modes: Iterable[str],
) -> None:
    """Refuse remote databases and environments not explicitly marked local."""
    try:
        url = make_url(database_url)
    except (ArgumentError, TypeError) as error:
        raise RuntimeError("Refusing to seed: DATABASE_URL is invalid.") from error

    if (url.host or "").lower() not in _LOCAL_HOSTS:
        raise RuntimeError(
            "Refusing to seed: DATABASE_URL must point to localhost, 127.0.0.1, or ::1."
        )

    modes = {str(mode).strip().lower() for mode in environment_modes if mode}
    if modes & _PRODUCTION_MODES:
        raise RuntimeError(
            "Refusing to seed: a production or staging environment marker is set."
        )
    if not debug and not modes & _LOCAL_MODES:
        raise RuntimeError(
            "Refusing to seed: set APP_ENV=development (or local/test) to confirm this is not production."
        )


def assert_safe_seed_target() -> None:
    dotenv = dotenv_values(Path(__file__).with_name(".env"))
    modes = []
    for key in _MODE_KEYS:
        process_value = os.environ.get(key)
        file_value = dotenv.get(key)
        if process_value:
            modes.append(process_value)
        if file_value:
            modes.append(file_value)
    validate_seed_target(settings.DATABASE_URL, settings.DEBUG, modes)


def render_seed_data_markdown() -> str:
    lines = [
        "# CYBREZ Local Demo Data",
        "",
        "> **LOCAL DEMO DATA ONLY.** These fictional accounts and shared demo password are for a local development database. Never reuse them in production or with real services.",
        "",
        "The seed script creates 50 fictional accounts and nine organizations (including an intentionally empty school). It fills shared-core projects, tasks, comments, workspace snapshots, organization units, invitations, notifications and preferences, stub email/push delivery logs, marketplace profiles and services, messages, and activity history, plus school rooms, courses, classes, events, and an enrolled student with an assignment submission. All account emails use `example.com`.",
        "",
        "## Run it (PowerShell)",
        "",
        "From `C:\\CYBREZ\\Cybrez-core-api`, with local PostgreSQL running:",
        "",
        "```powershell",
        "$env:APP_ENV = 'development'",
        ".\\.venv\\Scripts\\python.exe -m alembic upgrade head",
        ".\\.venv\\Scripts\\python.exe seed.py",
        "```",
        "",
        "The script refuses remote database hosts and production/staging markers. If no environment mode is set and `DEBUG` is off, it requires the explicit `APP_ENV=development` shown above. It only creates or reuses its `demo.*@example.com` accounts and `CYBREZ Demo ...` organizations; it never deletes or resets records.",
        "",
        f"Every account below uses the same local-only password: `{DEMO_PASSWORD}`.",
        "",
        "| Email | Password | Account role and organization roles | Organization(s) | Good for testing |",
        "| --- | --- | --- | --- | --- |",
    ]

    for account in ACCOUNT_MANIFEST:
        membership_items = account["memberships"]
        role_labels = [f"{account['user_role']} account"]
        organization_names = []
        for membership in membership_items:
            role_labels.append(
                f"{membership['role']} in {membership['organization_name']}"
            )
            organization_names.append(str(membership["organization_name"]))
        invitation = _DEMO_INVITATIONS.get(int(account["index"]))
        if invitation is not None:
            school_name = next(
                str(item["name"])
                for item in ORGANIZATION_SPECS
                if item["key"] == "school_nairobi"
            )
            role_labels.append(
                f"{invitation['status']} invitation to {school_name} as {invitation['role']}"
            )
            if invitation["status"] != "accepted":
                organization_names.append(
                    f"{school_name} ({invitation['status']} invitation)"
                )
        lines.append(
            "| "
            + " | ".join(
                (
                    str(account["email"]),
                    str(account["password"]),
                    "; ".join(role_labels),
                    ", ".join(organization_names),
                    str(account["purpose"]),
                )
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## Seeded feature coverage",
            "",
            "- Accounts and profiles; multiple organization memberships; all five organization roles.",
            "- CYBREZ Demo Restaurant Nairobi has a menu, five tables with a QR code and orders. It also cooks for CYBREZ Demo Hotel Nairobi, where guests can book, check in, order and check out with a link.",
            "- General, school, hotel, restaurant, and logistics organizations. CYBREZ Demo Hotel Nairobi has room types, rooms, bookings, housekeeping and guest orders. The second hotel has no rooms yet. CYBREZ Demo Logistics Nairobi has vehicles, drivers and deliveries.",
            "- CYBREZ Demo University has schools, departments, a Registry, programmes, semesters, courses and four students. The Nairobi hotel and logistics company have departments with heads. All three have a task that waits for approval and a request that waits for an answer.",
            "- Departments, projects and tasks with varied statuses/priorities, assignees, reviewers, overdue due dates, comments, and empty project states.",
            "- Pending, accepted, and expired invitations; read and unread notifications; activity history.",
            "- Personas, public and private service offerings, directory entries, and a sample service conversation with messages.",
            "- School rooms, member-led courses, weekly classes without room/lecturer clashes, and past and upcoming events.",
            "",
            "The frontend's AI, communities, and tools folders are not mounted application routes and have no corresponding backend persistence/API in this version, so they are not seeded.",
            "",
            "The script prints table counts before and after each run. A second run should add zero records. Authentication tests create refresh-session rows, so run count comparisons before logging in.",
        ]
    )
    return "\n".join(lines) + "\n"


def _record_counts(db: Session) -> dict[str, int]:
    return {
        table.name: int(db.query(func.count()).select_from(table).scalar() or 0)
        for table in Base.metadata.sorted_tables
    }


def _ensure_accounts(db: Session) -> dict[int, User]:
    users = {}
    for account in ACCOUNT_MANIFEST:
        email = str(account["email"])
        role = str(account["user_role"])
        user = db.query(User).filter(User.email == email).first()
        if user is not None:
            if user.deleted_at is not None:
                raise RuntimeError(f"Demo account {email} is soft-deleted; no data was changed.")
            if not verify_password(str(account["password"]), user.hashed_password):
                raise RuntimeError(
                    f"Demo account {email} already exists with a different password; no data was changed."
                )
            if (
                user.full_name != account["full_name"]
                or user.role != role
                or not user.is_active
                or not user.is_verified
            ):
                raise RuntimeError(
                    f"Demo account {email} differs from the seed manifest; no data was changed."
                )
        else:
            user = AuthService.register(
                db,
                UserCreate(
                    email=email,
                    full_name=str(account["full_name"]),
                    password=str(account["password"]),
                ),
            )
            user.role = role
            user.is_verified = True
            user.is_active = True
            db.commit()
            db.refresh(user)
        users[int(account["index"])] = user
    return users


def _ensure_organizations(
    db: Session,
    users: dict[int, User],
) -> dict[str, Organization]:
    organizations = {}
    for spec in ORGANIZATION_SPECS:
        name = str(spec["name"])
        slug = OrganizationService.generate_slug(name)
        organization = db.query(Organization).filter(Organization.slug == slug).first()
        owner = users[int(spec["owner"])]
        if organization is not None:
            if organization.deleted_at is not None:
                raise RuntimeError(
                    f"Demo organization {slug} is soft-deleted; no data was changed."
                )
            if (
                organization.name != name
                or organization.organization_type != spec["type"]
                or organization.owner_id != owner.public_id
            ):
                raise RuntimeError(
                    f"Organization slug {slug} is already used by different data; no data was changed."
                )
        else:
            organization = OrganizationService.create(
                db,
                owner,
                OrganizationCreate(
                    name=name,
                    description=str(spec["description"]),
                    is_directory_visible=bool(spec["directory_visible"]),
                    organization_type=OrganizationType(str(spec["type"])),
                ),
            )
        organizations[str(spec["key"])] = organization
    return organizations


def _ensure_memberships(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
) -> None:
    for spec in ORGANIZATION_SPECS:
        org_key = str(spec["key"])
        organization = organizations[org_key]
        indices = sorted(set(spec["members"]) | {int(spec["owner"])})
        for index in indices:
            expected_role = _membership_role(
                org_key,
                index,
                int(spec["owner"]),
            )
            user = users[index]
            membership = (
                db.query(Membership)
                .filter(
                    Membership.organization_id == organization.public_id,
                    Membership.user_id == user.public_id,
                )
                .first()
            )
            if membership is not None:
                if membership.role != expected_role:
                    raise RuntimeError(
                        f"Seed membership for {user.email} in {organization.name} has a different role; no data was changed."
                    )
                continue
            if expected_role == Roles.OWNER:
                db.add(
                    Membership(
                        organization_id=organization.public_id,
                        user_id=user.public_id,
                        role=Roles.OWNER,
                    )
                )
                db.commit()
            else:
                MembershipService.add_member(
                    db,
                    organization.public_id,
                    user.public_id,
                    expected_role,
                    granter_role=Roles.OWNER,
                )


def _ensure_unit(
    db: Session,
    organization: Organization,
    name: str,
    description: str,
    parent: OrganizationUnit | None = None,
) -> OrganizationUnit:
    unit = (
        db.query(OrganizationUnit)
        .filter(
            OrganizationUnit.organization_id == organization.public_id,
            OrganizationUnit.name == name,
        )
        .first()
    )
    if unit is not None:
        if unit.deleted_at is not None:
            raise RuntimeError(f"Demo unit {name} is soft-deleted; no data was changed.")
        if unit.parent_unit_id != (parent.id if parent else None):
            raise RuntimeError(f"Demo unit {name} has a different parent; no data was changed.")
        return unit

    unit = OrganizationUnit(
        organization_id=organization.public_id,
        name=name,
        description=description,
        parent_unit_id=parent.id if parent else None,
    )
    db.add(unit)
    db.flush()
    return unit


def _ensure_unit_member(
    db: Session,
    organization: Organization,
    unit: OrganizationUnit,
    user: User,
) -> None:
    existing = (
        db.query(OrganizationUnitMembership)
        .filter(
            OrganizationUnitMembership.organization_unit_id == unit.id,
            OrganizationUnitMembership.user_id == user.public_id,
        )
        .first()
    )
    if existing is None:
        OrganizationUnitMembershipService.add_member(
            db,
            organization.public_id,
            unit.public_id,
            user.public_id,
        )


def _ensure_project(
    db: Session,
    organization: Organization,
    owner: User,
    name: str,
    description: str,
) -> Project:
    project = (
        db.query(Project)
        .filter(
            Project.organization_id == organization.public_id,
            Project.name == name,
        )
        .first()
    )
    if project is not None:
        if project.deleted_at is not None:
            raise RuntimeError(f"Demo project {name} is soft-deleted; no data was changed.")
        return project
    return ProjectService.create(
        db,
        organization,
        owner,
        ProjectCreate(name=name, description=description),
    )


def _ensure_task(
    db: Session,
    project: Project,
    creator: User,
    title: str,
    description: str,
    status: TaskStatus,
    priority: TaskPriority,
    assignee: User | None,
    reviewer: User | None,
    unit: OrganizationUnit | None,
    due_days: int | None,
    *,
    result: str | None = None,
    reviewer_feedback: str | None = None,
    submitted_days_ago: int | None = None,
    reviewed_days_ago: int | None = None,
) -> Task:
    task = (
        db.query(Task)
        .filter(Task.project_id == project.id, Task.title == title)
        .first()
    )
    if task is not None:
        if task.deleted_at is not None:
            raise RuntimeError(f"Demo task {title} is soft-deleted; no data was changed.")
        return task

    now = datetime.now(timezone.utc)
    due_date = now + timedelta(days=due_days) if due_days is not None else None
    task = TaskService.create(
        db,
        project,
        creator,
        TaskCreate(
            title=title,
            description=description,
            status=status,
            priority=priority,
            assignee_id=assignee.public_id if assignee else None,
            reviewer_id=reviewer.public_id if reviewer else None,
            organization_unit_id=unit.public_id if unit else None,
            due_date=due_date,
        ),
    )
    if result is not None:
        task.result = result
    if reviewer_feedback is not None:
        task.reviewer_feedback = reviewer_feedback
    if submitted_days_ago is not None:
        task.submitted_at = now - timedelta(days=submitted_days_ago)
    if reviewed_days_ago is not None:
        task.reviewed_at = now - timedelta(days=reviewed_days_ago)
    if result is not None or reviewer_feedback is not None:
        db.commit()
        db.refresh(task)
    return task


def _ensure_persona(
    db: Session,
    user: User,
    persona_type: PersonaType,
    display_name: str,
    slug: str,
    bio: str,
    *,
    is_public: bool,
    is_directory_visible: bool,
) -> Persona:
    persona = (
        db.query(Persona)
        .filter(
            Persona.user_id == user.id,
            Persona.type == persona_type.value,
        )
        .first()
    )
    if persona is not None:
        if persona.deleted_at is not None:
            raise RuntimeError(f"Demo persona {slug} is soft-deleted; no data was changed.")
        return persona
    return PersonaService.create(
        db,
        user.id,
        PersonaCreate(
            type=persona_type,
            display_name=display_name,
            slug=slug,
            bio=bio,
            is_public=is_public,
            is_directory_visible=is_directory_visible,
        ),
    )


def _ensure_service(
    db: Session,
    user: User,
    persona: Persona,
    title: str,
    category: str,
    summary: str,
    details: str,
    rate_description: str,
    is_published: bool,
) -> ServiceOffering:
    offering = (
        db.query(ServiceOffering)
        .filter(
            ServiceOffering.provider_user_id == user.public_id,
            ServiceOffering.title == title,
        )
        .first()
    )
    if offering is not None:
        if offering.deleted_at is not None:
            raise RuntimeError(f"Demo service {title} is soft-deleted; no data was changed.")
        return offering
    created = ServiceOfferingService.create(
        db,
        user,
        ServiceOfferingCreate(
            persona_public_id=persona.public_id,
            title=title,
            category=category,
            summary=summary,
            details=details,
            rate_description=rate_description,
            is_published=is_published,
        ),
    )
    return created


def _ensure_notification(
    db: Session,
    user: User,
    title: str,
    message: str,
    *,
    is_read: bool,
) -> None:
    existing = (
        db.query(Notification)
        .filter(Notification.user_id == user.id, Notification.title == title)
        .first()
    )
    notification = existing
    if notification is None:
        notification = NotificationService.create(db, user, title, message)
        if notification is not None:
            notification.is_read = is_read
            db.commit()
    if notification is None:
        return
    preferences = NotificationService.get_preferences(db, user)
    for channel, enabled in (
        ("email", preferences["email_enabled"]),
        ("push", preferences["push_enabled"]),
    ):
        if not enabled:
            continue
        already_logged = (
            db.query(NotificationDeliveryLog)
            .filter(
                NotificationDeliveryLog.notification_id == notification.id,
                NotificationDeliveryLog.channel == channel,
            )
            .first()
        )
        if already_logged is None:
            db.add(
                NotificationDeliveryLog(
                    notification_id=notification.id,
                    channel=channel,
                    status="stub_logged",
                )
            )
    db.commit()


def _ensure_school_room(
    db: Session,
    organization: Organization,
    name: str,
) -> SchoolRoom:
    room = (
        db.query(SchoolRoom)
        .filter(
            SchoolRoom.organization_id == organization.public_id,
            SchoolRoom.name == name,
        )
        .first()
    )
    if room is not None:
        return room
    room = SchoolRoom(organization_id=organization.public_id, name=name)
    db.add(room)
    db.flush()
    return room


def _ensure_school_course(
    db: Session,
    organization: Organization,
    name: str,
    lecturer: User,
) -> SchoolCourse:
    course = (
        db.query(SchoolCourse)
        .filter(
            SchoolCourse.organization_id == organization.public_id,
            SchoolCourse.name == name,
        )
        .first()
    )
    if course is not None:
        if course.lecturer_id != lecturer.public_id:
            raise RuntimeError(f"Demo course {name} has a different lecturer; no data was changed.")
        return course
    course = SchoolCourse(
        organization_id=organization.public_id,
        name=name,
        lecturer_id=lecturer.public_id,
    )
    db.add(course)
    db.flush()
    return course


def _ensure_school_schedule(
    db: Session,
    organization: Organization,
    course: SchoolCourse,
    room: SchoolRoom,
    weekday: int,
    start_time: time,
    end_time: time,
) -> SchoolSchedule:
    schedule = (
        db.query(SchoolSchedule)
        .filter(
            SchoolSchedule.organization_id == organization.public_id,
            SchoolSchedule.course_id == course.id,
            SchoolSchedule.room_id == room.id,
            SchoolSchedule.weekday == weekday,
            SchoolSchedule.start_time == start_time,
            SchoolSchedule.end_time == end_time,
        )
        .first()
    )
    if schedule is not None:
        return schedule

    overlaps = (
        db.query(SchoolSchedule)
        .join(SchoolCourse, SchoolSchedule.course_id == SchoolCourse.id)
        .filter(
            SchoolSchedule.organization_id == organization.public_id,
            SchoolSchedule.weekday == weekday,
            SchoolSchedule.start_time < end_time,
            SchoolSchedule.end_time > start_time,
        )
        .all()
    )
    for existing in overlaps:
        if existing.room_id == room.id:
            raise RuntimeError(f"Seed timetable would clash in room {room.name}.")
        if existing.course.lecturer_id == course.lecturer_id:
            raise RuntimeError(f"Seed timetable would clash for lecturer {course.lecturer_name}.")

    schedule = SchoolSchedule(
        organization_id=organization.public_id,
        course_id=course.id,
        room_id=room.id,
        weekday=weekday,
        start_time=start_time,
        end_time=end_time,
    )
    db.add(schedule)
    db.flush()
    return schedule


def _ensure_school_event(
    db: Session,
    organization: Organization,
    title: str,
    event_date: date,
    event_time: time,
    place: str,
) -> SchoolEvent:
    event = (
        db.query(SchoolEvent)
        .filter(
            SchoolEvent.organization_id == organization.public_id,
            SchoolEvent.title == title,
        )
        .first()
    )
    if event is not None:
        return event
    event = SchoolEvent(
        organization_id=organization.public_id,
        title=title,
        event_date=event_date,
        event_time=event_time,
        place=place,
    )
    db.add(event)
    db.flush()
    return event


def _ensure_school_course_enrollment(
    db: Session,
    course: SchoolCourse,
    student: User,
) -> SchoolCourseEnrollment:
    if student.public_id == course.lecturer_id:
        raise RuntimeError("The demo student cannot be the course lecturer.")
    membership = (
        db.query(Membership)
        .filter(
            Membership.organization_id == course.organization_id,
            Membership.user_id == student.public_id,
        )
        .first()
    )
    if membership is None or membership.role != Roles.STUDENT:
        raise RuntimeError(
            f"Seed student {student.email} must have the student role in the school."
        )
    enrollment = (
        db.query(SchoolCourseEnrollment)
        .filter(
            SchoolCourseEnrollment.course_id == course.id,
            SchoolCourseEnrollment.student_id == student.public_id,
        )
        .first()
    )
    if enrollment is not None:
        return enrollment
    enrollment = SchoolCourseEnrollment(
        course_id=course.id,
        student_id=student.public_id,
    )
    db.add(enrollment)
    db.flush()
    return enrollment


def _ensure_school_assignment(
    db: Session,
    organization: Organization,
    course: SchoolCourse,
    lecturer: User,
) -> SchoolAssignment:
    assignment = (
        db.query(SchoolAssignment)
        .filter(
            SchoolAssignment.organization_id == organization.public_id,
            SchoolAssignment.course_id == course.id,
            SchoolAssignment.title == "Demo: Environmental Science Lab Report",
        )
        .first()
    )
    if assignment is not None:
        return assignment
    assignment = SchoolAssignment(
        organization_id=organization.public_id,
        course_id=course.id,
        created_by=lecturer.public_id,
        title="Demo: Environmental Science Lab Report",
        instructions="Summarize the fictional field observations and your conclusion.",
        due_at=datetime.now(timezone.utc) + timedelta(days=7),
        allowed_file_types=[".txt"],
        max_file_size_bytes=1024 * 1024,
    )
    db.add(assignment)
    db.flush()
    return assignment


def _ensure_school_submission(
    db: Session,
    assignment: SchoolAssignment,
    student: User,
) -> SchoolSubmission:
    submission = (
        db.query(SchoolSubmission)
        .filter(
            SchoolSubmission.assignment_id == assignment.id,
            SchoolSubmission.student_id == student.public_id,
        )
        .first()
    )
    if submission is not None and submission.versions:
        return submission
    if submission is None:
        submission = SchoolSubmission(
            assignment_id=assignment.id,
            student_id=student.public_id,
            submitted_at=datetime.now(timezone.utc),
        )
        db.add(submission)
        db.flush()

    upload_dir = Path(__file__).resolve().parent / settings.SCHOOL_UPLOAD_DIR
    storage_key = LocalFileStorage(upload_dir).save(
        b"Demo student submission: fictional field observations and conclusions.",
        ".txt",
    )
    db.add(
        SchoolSubmissionVersion(
            submission_id=submission.id,
            version_number=1,
            storage_key=storage_key,
            original_filename="environmental-science-report.txt",
            content_type="text/plain",
            file_size_bytes=len(
                b"Demo student submission: fictional field observations and conclusions."
            ),
        )
    )
    db.flush()
    return submission


def _ensure_invitation(
    db: Session,
    organization: Organization,
    user: User,
    role: str,
    *,
    accepted: bool,
    expires_at: datetime,
    token: str,
) -> Invitation:
    invitation = (
        db.query(Invitation)
        .filter(
            Invitation.organization_id == organization.public_id,
            Invitation.email == user.email,
        )
        .first()
    )
    if invitation is not None:
        return invitation
    invitation = Invitation(
        organization_id=organization.public_id,
        email=user.email,
        role=role,
        token=token,
        accepted=accepted,
        expires_at=expires_at,
    )
    db.add(invitation)
    db.flush()
    return invitation


def _seed_organizations_and_members(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
) -> None:
    _ensure_memberships(db, users, organizations)


def _seed_school(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
    academic_unit: OrganizationUnit,
) -> None:
    organization = organizations["school_nairobi"]
    rooms = {
        name: _ensure_school_room(db, organization, name)
        for name in (
            "Main Lecture Hall",
            "Science Laboratory",
            "Computer Lab 2",
            "Tutorial Room 4",
        )
    }
    courses = (
        _ensure_school_course(db, organization, "Applied Mathematics", users[4]),
        _ensure_school_course(db, organization, "Environmental Science", users[14]),
        _ensure_school_course(db, organization, "Digital Skills", users[16]),
        _ensure_school_course(db, organization, "Kiswahili Communication", users[20]),
    )
    student = users[36]
    _ensure_school_course_enrollment(db, courses[1], student)
    assignment = _ensure_school_assignment(
        db,
        organization,
        courses[1],
        users[14],
    )
    _ensure_school_submission(db, assignment, student)
    schedules = (
        (
            courses[0],
            rooms["Main Lecture Hall"],
            datetime.now().astimezone().weekday(),
            time(14, 30),
            time(15, 30),
        ),
        (courses[0], rooms["Main Lecture Hall"], 0, time(9, 0), time(10, 0)),
        (courses[1], rooms["Science Laboratory"], 0, time(10, 0), time(11, 0)),
        (courses[2], rooms["Computer Lab 2"], 1, time(9, 0), time(10, 30)),
        (courses[3], rooms["Tutorial Room 4"], 2, time(13, 0), time(14, 0)),
    )
    for course, room, weekday, starts, ends in schedules:
        _ensure_school_schedule(
            db,
            organization,
            course,
            room,
            weekday,
            starts,
            ends,
        )

    today = datetime.now(timezone.utc).date()
    _ensure_school_event(
        db,
        organization,
        "Demo: Community Science Day",
        today - timedelta(days=28),
        time(10, 0),
        "Main Lecture Hall",
    )
    _ensure_school_event(
        db,
        organization,
        "Demo: Term Planning Forum",
        today + timedelta(days=18),
        time(14, 0),
        "School Library",
    )
    _ensure_school_event(
        db,
        organization,
        "Demo: Career Mentorship Fair",
        today + timedelta(days=50),
        time(9, 30),
        "School Courtyard",
    )


def _seed_projects_and_tasks(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
    academic_unit: OrganizationUnit,
) -> dict[str, Task]:
    owner = users[1]
    manager = users[3]
    employee = users[4]
    viewer = users[5]
    school = organizations["school_nairobi"]

    active_project = _ensure_project(
        db,
        school,
        owner,
        "Demo: Nairobi Campus Readiness",
        "Term-start preparations for a fictional Nairobi school.",
    )
    tasks = {}
    task_specs = (
        (
            "Demo: Submit overdue laboratory inventory",
            "The weekly laboratory stock count is late.",
            TaskStatus.todo,
            TaskPriority.high,
            employee,
            manager,
            academic_unit,
            -8,
            None,
            None,
            None,
            None,
        ),
        (
            "Demo: Prepare today's class briefing",
            "Review the lesson materials and classroom setup for today's class.",
            TaskStatus.todo,
            TaskPriority.medium,
            employee,
            manager,
            academic_unit,
            0,
            None,
            None,
            None,
            None,
        ),
        (
            "Demo: Prepare classroom accessibility checklist",
            "Check ramps, seating, and classroom signage before term begins.",
            TaskStatus.in_progress,
            TaskPriority.medium,
            employee,
            manager,
            academic_unit,
            7,
            None,
            None,
            None,
            None,
        ),
        (
            "Demo: Review science-club activity plan",
            "The assignee submitted the activity plan for review.",
            TaskStatus.review,
            TaskPriority.high,
            employee,
            manager,
            academic_unit,
            2,
            "The draft plan is ready for a manager review.",
            None,
            1,
            None,
        ),
        (
            "Demo: Publish library opening notice",
            "A completed task with review history.",
            TaskStatus.done,
            TaskPriority.low,
            employee,
            manager,
            academic_unit,
            -12,
            "The notice was posted on the staff board.",
            "Approved; the dates and contact point are clear.",
            10,
            9,
        ),
        (
            "Demo: Resolve water tank inspection note",
            "A blocked task waiting for an external inspection date.",
            TaskStatus.blocked,
            TaskPriority.urgent,
            employee,
            manager,
            academic_unit,
            -3,
            None,
            None,
            None,
            None,
        ),
        (
            "Demo: Choose student reading-circle books",
            "An unassigned task with no due date for empty-assignment testing.",
            TaskStatus.todo,
            TaskPriority.low,
            None,
            manager,
            None,
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "Demo: Confirm class representative meeting",
            "A viewer-assigned example for read-only personal work.",
            TaskStatus.todo,
            TaskPriority.medium,
            viewer,
            manager,
            None,
            14,
            None,
            None,
            None,
            None,
        ),
    )
    for (
        title,
        description,
        status,
        priority,
        assignee,
        reviewer,
        unit,
        due_days,
        result,
        reviewer_feedback,
        submitted_days_ago,
        reviewed_days_ago,
    ) in task_specs:
        tasks[str(title)] = _ensure_task(
            db,
            active_project,
            owner,
            str(title),
            str(description),
            status,
            priority,
            assignee,
            reviewer,
            unit,
            due_days,
            result=result,
            reviewer_feedback=reviewer_feedback,
            submitted_days_ago=submitted_days_ago,
            reviewed_days_ago=reviewed_days_ago,
        )

    archived_project = _ensure_project(
        db,
        school,
        owner,
        "Demo: Previous Term Notice Board",
        "An archived project kept for history and restore testing.",
    )
    _ensure_task(
        db,
        archived_project,
        owner,
        "Demo: Archive the previous term notice",
        "Historical task kept with its archived project.",
        TaskStatus.done,
        TaskPriority.low,
        employee,
        manager,
        None,
        -35,
        result="Previous notice archived after the term ended.",
        submitted_days_ago=40,
        reviewed_days_ago=38,
    )
    if not archived_project.is_archived:
        ProjectService.archive(db, archived_project, owner)

    completed_project = _ensure_project(
        db,
        school,
        owner,
        "Demo: 2026 Community Learning Day",
        "A finished project with a completed task.",
    )
    completed_task = _ensure_task(
        db,
        completed_project,
        owner,
        "Demo: Record community learning attendance",
        "Completed attendance summary for a past school event.",
        TaskStatus.done,
        TaskPriority.medium,
        employee,
        manager,
        academic_unit,
        -25,
        result="Attendance summary was recorded.",
        reviewer_feedback="Approved for the project archive.",
        submitted_days_ago=30,
        reviewed_days_ago=28,
    )
    workspace_blocks = [
        {
            "id": "demo-learning-day-summary",
            "type": "TEXT",
            "title": "Learning day summary",
            "content": (
                "Families and learners met at the Nairobi campus. "
                "Attendance was recorded and the reading activities finished on time."
            ),
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "x": 64,
            "y": 64,
        },
        {
            "id": "demo-learning-day-checklist",
            "type": "CHECKLIST",
            "title": "Close-out checks",
            "checklistItems": [
                {
                    "id": "demo-check-attendance",
                    "text": "Attendance summary saved",
                    "completed": True,
                },
                {
                    "id": "demo-check-followup",
                    "text": "Send follow-up reading list",
                    "completed": False,
                },
            ],
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "x": 424,
            "y": 64,
        },
    ]
    if not completed_project.is_completed:
        ProjectService.complete(
            db,
            completed_project,
            owner,
            ProjectCompleteRequest(
                workspaces=[
                    ProjectWorkspaceSnapshotEntry(
                        task_public_id=completed_task.public_id,
                        blocks=workspace_blocks,
                    )
                ]
            ),
        )
    else:
        snapshot = dict(completed_project.workspace_snapshot or {})
        task_key = str(completed_task.public_id)
        if task_key not in snapshot:
            snapshot[task_key] = workspace_blocks
            completed_project.workspace_snapshot = snapshot
            db.add(completed_project)
            db.commit()

    _ensure_project(
        db,
        organizations["general_nakuru"],
        users[13],
        "Demo: Future Library Proposal (Empty)",
        "Intentionally has no tasks, for project and task empty states.",
    )
    hotel_project = _ensure_project(
        db,
        organizations["hotel_nairobi"],
        users[8],
        "Demo: Guest Welcome Improvements",
        "Shared project and task examples in a hotel-type organization.",
    )
    _ensure_task(
        db,
        hotel_project,
        users[8],
        "Demo: Review guest welcome checklist",
        "A fictional checklist task assigned to a hotel team member.",
        TaskStatus.in_progress,
        TaskPriority.medium,
        users[4],
        users[6],
        None,
        5,
    )
    logistics_project = _ensure_project(
        db,
        organizations["logistics_nairobi"],
        users[10],
        "Demo: Nairobi Delivery Route Pilot",
        "Shared project and task examples in a logistics-type organization.",
    )
    _ensure_task(
        db,
        logistics_project,
        users[10],
        "Demo: Confirm pilot delivery hand-off",
        "A fictional hand-off task for a local route pilot.",
        TaskStatus.todo,
        TaskPriority.high,
        users[4],
        users[2],
        None,
        3,
    )
    return tasks


def _seed_units(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
) -> OrganizationUnit:
    school = organizations["school_nairobi"]
    academics = _ensure_unit(
        db,
        school,
        "Demo: Academic Affairs",
        "School-wide curriculum and term coordination.",
    )
    sciences = _ensure_unit(
        db,
        school,
        "Demo: Science Department",
        "A nested unit for science courses and activities.",
        parent=academics,
    )
    _ensure_unit_member(db, school, academics, users[3])
    _ensure_unit_member(db, school, academics, users[4])
    _ensure_unit_member(db, school, sciences, users[14])
    db.commit()
    return academics


def _seed_invitations_and_notifications(
    db: Session,
    users: dict[int, User],
    organizations: dict[str, Organization],
) -> None:
    school = organizations["school_nairobi"]
    now = datetime.now(timezone.utc)

    pending_user = users[49]
    pending = (
        db.query(Invitation)
        .filter(
            Invitation.organization_id == school.public_id,
            Invitation.email == pending_user.email,
        )
        .first()
    )
    if pending is None:
        InvitationService.create_invitation(
            db,
            school,
            InvitationCreate(email=pending_user.email, role=Roles.VIEWER),
            unit=db.query(OrganizationUnit)
            .filter(
                OrganizationUnit.organization_id == school.public_id,
                OrganizationUnit.deleted_at.is_(None),
            )
            .order_by(OrganizationUnit.id)
            .first(),
            invited_by=db.query(User).filter(User.public_id == school.owner_id).one(),
        )

    accepted_user = users[48]
    accepted_membership = (
        db.query(Membership)
        .filter(
            Membership.organization_id == school.public_id,
            Membership.user_id == accepted_user.public_id,
        )
        .first()
    )
    if accepted_membership is None:
        MembershipService.add_member(
            db,
            school.public_id,
            accepted_user.public_id,
            Roles.EMPLOYEE,
            granter_role=Roles.OWNER,
        )
    _ensure_invitation(
        db,
        school,
        accepted_user,
        Roles.EMPLOYEE,
        accepted=True,
        expires_at=now - timedelta(days=10),
        token="cybrez-local-demo-accepted-invitation",
    )

    _ensure_invitation(
        db,
        school,
        users[50],
        Roles.VIEWER,
        accepted=False,
        expires_at=now - timedelta(days=2),
        token="cybrez-local-demo-expired-invitation",
    )
    _ensure_notification(
        db,
        users[1],
        "Demo: Weekly school timetable updated",
        "Four fictional classes are available in the Nairobi school timetable.",
        is_read=False,
    )
    _ensure_notification(
        db,
        users[4],
        "Demo: Task awaiting review",
        "A school task has been submitted for review.",
        is_read=False,
    )
    _ensure_notification(
        db,
        users[3],
        "Demo: Previous task update",
        "A fictional task update was marked as read.",
        is_read=True,
    )


def _seed_notification_preferences(
    db: Session,
    users: dict[int, User],
) -> None:
    examples = (
        (users[1], {"email_enabled": True}),
        (users[4], {"push_enabled": True}),
    )
    for user, preferences in examples:
        existing = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user.id)
            .first()
        )
        if existing is None:
            db.add(
                NotificationPreference(
                    user_id=user.id,
                    **preferences,
                )
            )
    db.commit()


def _seed_marketplace_and_messages(
    db: Session,
    users: dict[int, User],
) -> None:
    professional = _ensure_persona(
        db,
        users[31],
        PersonaType.PROFESSIONAL,
        "Demo: Wema Learning Studio",
        "demo-wema-learning-studio",
        "A fictional Nairobi-based learning and spreadsheet coaching profile.",
        is_public=True,
        is_directory_visible=True,
    )
    business = _ensure_persona(
        db,
        users[32],
        PersonaType.BUSINESS,
        "Demo: Bahari Design Workshop",
        "demo-bahari-design-workshop",
        "A fictional Mombasa design and print workshop profile.",
        is_public=True,
        is_directory_visible=True,
    )
    private_persona = _ensure_persona(
        db,
        users[33],
        PersonaType.CONSUMER,
        "Demo: Private Reading Profile",
        "demo-private-reading-profile",
        "A private fictional profile for privacy and unpublished-listing checks.",
        is_public=False,
        is_directory_visible=False,
    )
    _ensure_persona(
        db,
        users[34],
        PersonaType.INSTITUTION,
        "Demo: Lakeview Community Centre",
        "demo-lakeview-community-centre",
        "A fictional community learning centre in Kisumu.",
        is_public=True,
        is_directory_visible=True,
    )

    offering = _ensure_service(
        db,
        users[31],
        professional,
        "Demo: Spreadsheet Skills Sessions",
        "Training",
        "Practical spreadsheet lessons for small teams and community groups.",
        "Fictional sessions cover budgets, simple stock lists, and clear reports. Sessions are arranged locally and use sample data only.",
        "KES 2,000 per session",
        True,
    )
    _ensure_service(
        db,
        users[32],
        business,
        "Demo: Community Poster Design",
        "Design",
        "A fictional poster and print-preparation service for local events.",
        "The sample listing covers poster layout, accessible text, and print-ready files for made-up community events.",
        "KES 3,500 per project",
        True,
    )
    _ensure_service(
        db,
        users[33],
        private_persona,
        "Demo: Private Draft Service",
        "Other",
        "A fictional unpublished service for empty directory and draft testing.",
        "This private example should remain hidden from public service search.",
        None,
        False,
    )

    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.service_offering_id == offering.id,
            Conversation.requester_user_id == users[25].public_id,
        )
        .first()
    )
    if conversation is None:
        ConversationService.start(
            db,
            users[25],
            offering.public_id,
            "Hello, could you share available dates for a small team session?",
        )
        conversation = (
            db.query(Conversation)
            .filter(
                Conversation.service_offering_id == offering.id,
                Conversation.requester_user_id == users[25].public_id,
            )
            .first()
        )
    if conversation is None:
        raise RuntimeError("Could not create the demo service conversation.")
    provider_reply = (
        db.query(DirectMessage)
        .filter(
            DirectMessage.conversation_id == conversation.id,
            DirectMessage.sender_user_id == users[31].public_id,
        )
        .first()
    )
    if provider_reply is None:
        ConversationService.send(
            db,
            users[31],
            conversation.public_id,
            "The demo calendar has a sample opening next week; no real booking is being made.",
        )


def _seed_announcements_and_events(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    now = datetime.now(timezone.utc)
    for key, owner, title, body, event, place in (
        ("school_nairobi", 1, "Demo: Library hours", "The library closes at 18:00 this week.",
         "Demo: Parents evening", "Main hall"),
        ("hotel_nairobi", 8, "Demo: New breakfast time", "Breakfast now starts at 06:30.",
         "Demo: Fire drill", "Front desk"),
        ("logistics_nairobi", 10, "Demo: Road works", "Avoid the city centre before 10:00.",
         "Demo: Driver meeting", "Depot"),
    ):
        organization = organizations[key]
        if (
            db.query(Announcement.id)
            .filter(
                Announcement.organization_id == organization.public_id,
                Announcement.title == title,
            )
            .first()
        ):
            continue
        author = users[owner].public_id
        db.add_all(
            [
                Announcement(
                    organization_id=organization.public_id,
                    author_id=author,
                    title=title,
                    body=body,
                ),
                OrganizationEvent(
                    organization_id=organization.public_id,
                    created_by=author,
                    title=event,
                    place=place,
                    starts_at=now + timedelta(days=2),
                    ends_at=now + timedelta(days=2, hours=1),
                ),
            ]
        )
    db.commit()


def _seed_hotel(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    hotel_id = organizations["hotel_nairobi"].public_id
    if db.query(HotelRoom.id).filter(HotelRoom.organization_id == hotel_id).first():
        return
    types = {
        name: HotelRoomType(
            organization_id=hotel_id, name=name, capacity=capacity, nightly_price=price
        )
        for name, capacity, price in (
            ("Single", 1, 4500),
            ("Double", 2, 7000),
            ("Family", 4, 11000),
        )
    }
    db.add_all(types.values())
    db.flush()
    rooms = {
        number: HotelRoom(
            organization_id=hotel_id,
            number=number,
            room_type_id=types[type_name].id,
            housekeeping_status=status,
        )
        for number, type_name, status in (
            ("101", "Single", "ready"),
            ("102", "Single", "clean"),
            ("201", "Double", "ready"),
            ("202", "Double", "inspect"),
            ("203", "Double", "ready"),
            ("301", "Family", "ready"),
        )
    }
    db.add_all(rooms.values())
    db.flush()

    today = datetime.now().date()
    bookings = {}
    for guest, room, first, last, status in (
        ("Demo Guest Amina", "201", -1, 2, "checked_in"),
        ("Demo Guest Brian", "101", 0, 1, "booked"),
        ("Demo Guest Family Mwangi", "301", 3, 7, "booked"),
        ("Demo Guest Chloe", "102", -3, 0, "checked_out"),
        ("Demo Guest David", "203", 1, 3, "cancelled"),
    ):
        bookings[guest] = HotelBooking(
            organization_id=hotel_id,
            room_id=rooms[room].id,
            guest_name=guest,
            guest_phone="+254 700 000000",
            guests=1,
            check_in=today + timedelta(days=first),
            check_out=today + timedelta(days=last),
            status=status,
            nightly_price=rooms[room].room_type.nightly_price,
            created_by=users[8].public_id,
        )
    # This guest has left, and paid for three nights.
    bookings["Demo Guest Chloe"].amount_paid = 3 * types["Single"].nightly_price
    db.add_all(bookings.values())
    db.flush()
    guest = bookings["Demo Guest Amina"]
    guest.checked_in_at = datetime.now(timezone.utc) - timedelta(days=1)
    for category, details, status in (
        ("food", "Tea and two sandwiches", "new"),
        ("laundry", "One shirt, needed tomorrow", "in_progress"),
        ("request", "Extra pillow", "delivered"),
    ):
        db.add(
            HotelOrder(
                organization_id=hotel_id,
                booking_id=guest.id,
                category=category,
                details=details,
                status=status,
                created_by=users[8].public_id,
            )
        )
    db.commit()


def _seed_restaurant(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    place = organizations["restaurant_nairobi"]
    hotel = organizations["hotel_nairobi"]
    place_id = place.public_id
    if db.query(MenuItem.id).filter(MenuItem.organization_id == place_id).first():
        return
    restaurant = own_restaurant(db, place)
    restaurant.payment_note = "Demo: pay at the counter, or with M-Pesa till 000000."
    menu = {
        name: MenuItem(
            organization_id=place_id,
            section=section,
            name=name,
            description=description,
            price=price,
            is_available=name != "Fish of the day",
        )
        for section, name, description, price in (
            ("Starters", "Samosa", "Two pieces, beef or vegetable", 150),
            ("Starters", "Soup of the day", None, 250),
            ("Main dishes", "Pilau with kachumbari", "Spiced rice with beef", 550),
            ("Main dishes", "Chicken and chips", None, 700),
            ("Main dishes", "Fish of the day", "With ugali and greens", 900),
            ("Drinks", "Kenyan tea", None, 100),
            ("Drinks", "Fresh mango juice", None, 250),
            ("Drinks", "Water", "Half a litre", 80),
        )
    }
    tables = [
        RestaurantTable(organization_id=place_id, name=name)
        for name in ("Table 1", "Table 2", "Table 3", "Table 4", "Takeaway")
    ]
    db.add_all([*menu.values(), *tables])
    db.flush()

    settings = guest_settings(db, hotel.public_id)
    settings.restaurant_id = restaurant.id
    settings.online_booking = True
    settings.arrival_note = "Demo: your key is in the box next to the door. Breakfast is from 06:30."
    settings.payment_note = "Demo: pay at the front desk, or with M-Pesa till 000000."
    stay = (
        db.query(HotelBooking)
        .filter(
            HotelBooking.organization_id == hotel.public_id,
            HotelBooking.status == "checked_in",
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    for number, (table, status, minutes, note, dishes) in enumerate(
        (
            (tables[0], "served", 95, None, {"Samosa": 2, "Kenyan tea": 2}),
            (tables[2], "cooking", 12, "No onions please", {"Pilau with kachumbari": 1}),
            (None, "new", 4, None, {"Chicken and chips": 1, "Water": 2}),
            (tables[1], "new", 2, None, {"Soup of the day": 2, "Fresh mango juice": 2}),
        ),
        start=1,
    ):
        lines = [
            RestaurantOrderLine(name=name, price=menu[name].price, quantity=quantity)
            for name, quantity in dishes.items()
        ]
        db.add(
            RestaurantOrder(
                organization_id=place_id,
                number=number,
                request_key=uuid4(),
                table_id=table.id if table else None,
                booking_id=None if table else stay.id,
                on_room_bill=table is None,
                place=table.name if table else f"Room {stay.room.number}, {hotel.name}",
                note=note,
                status=status,
                total=sum(line.price * line.quantity for line in lines),
                created_at=now - timedelta(minutes=minutes),
                lines=lines,
            )
        )
    db.commit()


def _seed_logistics(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    company_id = organizations["logistics_nairobi"].public_id
    if (
        db.query(LogisticsVehicle.id)
        .filter(LogisticsVehicle.organization_id == company_id)
        .first()
    ):
        return
    vehicles = [
        LogisticsVehicle(organization_id=company_id, name=name, plate=plate, is_active=used)
        for name, plate, used in (
            ("Demo white van", "KDA 101A", True),
            ("Demo motorbike", "KMF 202B", True),
            ("Demo old truck", "KCA 303C", False),
        )
    ]
    db.add_all(vehicles)
    # User 33 is an employee and user 4 a manager in this organization.
    db.add_all(
        LogisticsDriver(organization_id=company_id, user_id=users[index].public_id)
        for index in (33, 4)
    )
    db.flush()

    now = datetime.now(timezone.utc)
    first = None
    for title, place, hours, status, driver, vehicle, reason in (
        ("Demo: Office chairs", "Westlands", -1, "in_transit", 33, 0, None),
        ("Demo: Medicine box", "Karen", 3, "assigned", 33, 0, None),
        ("Demo: Documents", "Upper Hill", 1, "assigned", 4, 1, None),
        ("Demo: Shop shelves", "Thika Road", 24, "pending", None, None, None),
        ("Demo: Printer paper", "Industrial Area", -24, "failed", 4, 1, "Shop was closed"),
    ):
        delivery = Delivery(
            organization_id=company_id,
            title=title,
            pickup_address="CYBREZ demo depot, Nairobi",
            dropoff_address=f"{place}, Nairobi",
            recipient_name="Demo Recipient",
            recipient_phone="+254 700 000000",
            scheduled_start=now + timedelta(hours=hours),
            scheduled_end=now + timedelta(hours=hours + 2),
            status=status,
            driver_id=users[driver].public_id if driver else None,
            vehicle_id=vehicles[vehicle].id if vehicle is not None else None,
            failure_reason=reason,
            picked_up_at=now if status == "in_transit" else None,
            finished_at=now - timedelta(hours=22) if status == "failed" else None,
            created_by=users[10].public_id,
        )
        db.add(delivery)
        first = first or delivery
    db.flush()
    db.add(
        DeliveryNote(
            organization_id=company_id,
            delivery_id=first.id,
            author_id=users[33].public_id,
            body="Use the back entrance.",
        )
    )
    db.commit()


def _seed_structure(
    db: Session,
    owner: User,
    organization: Organization,
    items: list[dict],
    people: Iterable[tuple[str, User, str, str]],
    school_level: str | None = None,
) -> dict[str, OrganizationUnit] | None:
    """Departments with people in them. None when they are already there."""
    company_id = organization.public_id
    if (
        db.query(OrganizationUnit.id)
        .filter(OrganizationUnit.organization_id == company_id)
        .first()
    ):
        return None
    units = {
        unit.name: unit
        for unit in OrganizationUnitService.create(
            db,
            company_id,
            owner,
            [OrganizationUnitSetupItem(**item) for item in items],
            school_level=school_level,
            first_time=True,
        )
    }
    for name, user, position, job_title in people:
        OrganizationUnitMembershipService.add_member(
            db, company_id, units[name].public_id, user.public_id,
            position, job_title, owner,
        )
    return units


def _seed_department_work(
    db: Session,
    organization: Organization,
    head: User,
    worker: User,
    unit: OrganizationUnit,
    project_name: str,
    submitted: tuple[str, str],
    open_task: str,
) -> Project:
    """One task that waits for the head, one still open, and a leave request."""
    project = ProjectService.create(
        db, organization, head,
        ProjectCreate(name=project_name),
        unit,
    )

    def give(title: str, days: int) -> Task:
        return TaskService.create(
            db, project, head,
            TaskCreate(
                title=title,
                status=TaskStatus.todo,
                priority=TaskPriority.medium,
                assignee_id=worker.public_id,
                organization_unit_id=unit.public_id,
                due_date=datetime.now(timezone.utc) + timedelta(days=days),
            ),
        )

    TaskService.submit_result(db, give(submitted[0], 2), worker, submitted[1])
    give(open_task, -1)
    today = local_today()
    StaffRequestService.create(
        db, organization.public_id, worker,
        StaffRequestCreate(
            kind="leave",
            title="Demo: Family visit",
            starts_on=today + timedelta(days=10),
            ends_on=today + timedelta(days=12),
        ),
    )
    return project


def _seed_university(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    university = organizations["university"]
    school_id = university.public_id
    units = _seed_structure(
        db, users[14], university,
        [
            {
                "name": "School of Law", "kind": "school",
                "children": [{"name": "Public Law"}, {"name": "Private Law"}],
            },
            {
                "name": "School of Business", "kind": "school",
                "children": [{"name": "Accounting and Finance"}],
            },
            {"name": "Registry", "function": "registry"},
            {"name": "Finance"},
            {"name": "Library"},
        ],
        [
            ("School of Law", users[15], "head", "Dean of Law"),
            ("Public Law", users[16], "head", "Head of Public Law"),
            ("Public Law", users[17], "member", "Lecturer"),
            ("School of Business", users[18], "head", "Dean of Business"),
            ("School of Business", users[19], "member", "Lecturer"),
            ("Registry", users[20], "head", "Registrar"),
        ],
        school_level="higher",
    )
    if units is None:
        return
    law = units["School of Law"]

    today = local_today()
    term = SchoolTerm(
        organization_id=school_id, name="Semester 1", number=1,
        starts_on=today - timedelta(days=14), ends_on=today + timedelta(days=90),
        registration_opens_on=today - timedelta(days=14),
        registration_closes_on=today + timedelta(days=30),
    )
    programme = SchoolProgramme(
        organization_id=school_id, name="Bachelor of Laws", years=4, unit_id=law.id
    )
    db.add_all([term, programme])
    db.flush()
    courses = []
    for code, name, unit, lecturer, required in (
        ("LAW 101", "Introduction to Law", "Public Law", 17, True),
        ("LAW 102", "Constitutional Law", "Public Law", 16, True),
        ("LAW 103", "Legal Writing", "Private Law", 17, False),
        ("BUS 101", "Principles of Accounting", "School of Business", 19, None),
    ):
        course = SchoolCourse(
            organization_id=school_id, code=code, name=name,
            unit_id=units[unit].id, lecturer_id=users[lecturer].public_id,
        )
        db.add(course)
        db.flush()
        courses.append(course)
        if required is not None:
            db.add(
                SchoolProgrammeCourse(
                    programme_id=programme.id, course_id=course.id,
                    year=1, semester=1, is_required=required,
                )
            )
    room = SchoolRoom(organization_id=school_id, name="Law Hall 1")
    db.add(room)
    db.flush()
    for weekday in range(5):
        db.add(
            SchoolSchedule(
                organization_id=school_id, course_id=courses[weekday % 2].id,
                room_id=room.id, term_id=term.id, weekday=weekday,
                start_time=time(9), end_time=time(11),
            )
        )
    for number, index in enumerate((40, 41, 42), start=1):
        student = SchoolStudentService.ensure(db, school_id, users[index].public_id)
        SchoolStudentService.move_to(db, student, law)
        student.admission_number = f"LAW/2026/{number:03d}"
        student.programme_id, student.year, student.intake = programme.id, 1, "2026"
    SchoolStudentService.ensure(db, school_id, users[43].public_id)
    db.commit()

    for index in (40, 41):
        student = SchoolStudentService.get(db, school_id, users[index].public_id)
        registration = SchoolStudentService.register(
            db, student, [course.public_id for course in courses[:3]]
        )
        if index == 41:
            SchoolStudentService.decide(db, registration, users[15], True)

    _seed_department_work(
        db, university, users[15], users[17], law, "Demo: Law curriculum review",
        ("Demo: Update the reading list", "The new list has 12 books."),
        "Demo: Mark the first assignment",
    )
    # The lecturer's request goes to the Head of Public Law, this one to the Dean.
    StaffRequestService.create(
        db, school_id, users[16],
        StaffRequestCreate(
            kind="purchase",
            title="Demo: Ten law books",
            details="For the Public Law shelf in the library.",
            amount=Decimal("24000"),
        ),
    )
    business = ProjectService.create(
        db, university, users[18],
        ProjectCreate(name="Demo: Business week"),
        units["School of Business"],
    )
    TaskService.create(
        db, business, users[18],
        TaskCreate(
            title="Demo: Give a talk about contracts",
            description="The School of Business asks the School of Law for a speaker.",
            status=TaskStatus.todo,
            priority=TaskPriority.medium,
            organization_unit_id=law.public_id,
        ),
    )


def _seed_company_departments(
    db: Session, users: dict[int, User], organizations: dict[str, Organization]
) -> None:
    hotel = organizations["hotel_nairobi"]
    units = _seed_structure(
        db, users[8], hotel,
        [
            {"name": "Front Office", "function": "front_office"},
            {"name": "Housekeeping", "function": "housekeeping"},
            {"name": "Food and Beverage", "function": "food_beverage"},
            {"name": "Kitchen", "function": "kitchen"},
            {"name": "Maintenance"},
        ],
        [
            ("Front Office", users[21], "head", "Front Office Manager"),
            ("Housekeeping", users[5], "head", "Head Housekeeper"),
            ("Front Office", users[1], "member", "Receptionist"),
            ("Kitchen", users[22], "member", "Cook"),
        ],
    )
    if units is not None:
        _seed_department_work(
            db, hotel, users[21], users[1], units["Front Office"],
            "Demo: Holiday season",
            ("Demo: Check the group booking", "All 14 names are confirmed."),
            "Demo: Update the price list",
        )

    _seed_structure(
        db, users[8], organizations["restaurant_nairobi"],
        [
            {"name": "Kitchen", "function": "kitchen"},
            {"name": "Service and Counter"},
        ],
        [
            ("Kitchen", users[13], "head", "Head Chef"),
            ("Kitchen", users[44], "member", "Cook"),
        ],
    )

    company = organizations["logistics_nairobi"]
    units = _seed_structure(
        db, users[10], company,
        [
            {"name": "Dispatch", "function": "dispatch"},
            {"name": "Fleet", "function": "fleet"},
            {"name": "Warehouse"},
            {"name": "Customer Service"},
        ],
        [
            ("Dispatch", users[25], "head", "Dispatch Manager"),
            ("Dispatch", users[33], "member", "Driver"),
            ("Fleet", users[29], "head", "Fleet Manager"),
        ],
    )
    if units is not None:
        _seed_department_work(
            db, company, users[25], users[33], units["Dispatch"],
            "Demo: Faster deliveries",
            ("Demo: Test the new route", "It saves 15 minutes."),
            "Demo: Clean the white van",
        )


def seed_database(db: Session) -> None:
    users = _ensure_accounts(db)
    organizations = _ensure_organizations(db, users)
    _seed_organizations_and_members(db, users, organizations)
    _seed_notification_preferences(db, users)
    academic_unit = _seed_units(db, users, organizations)
    _seed_school(db, users, organizations, academic_unit)
    tasks = _seed_projects_and_tasks(db, users, organizations, academic_unit)
    _seed_invitations_and_notifications(db, users, organizations)
    _seed_marketplace_and_messages(db, users)
    _seed_announcements_and_events(db, users, organizations)
    _seed_hotel(db, users, organizations)
    _seed_restaurant(db, users, organizations)
    _seed_logistics(db, users, organizations)
    _seed_university(db, users, organizations)
    _seed_company_departments(db, users, organizations)

    first_task = tasks["Demo: Submit overdue laboratory inventory"]
    if (
        db.query(Comment)
        .filter(
            Comment.task_id == first_task.id,
            Comment.user_id == users[4].id,
            Comment.content == "Demo: the laboratory count is ready for the team lead.",
        )
        .first()
        is None
    ):
        CommentService.create(
            db,
            first_task,
            users[4],
            CommentCreate(
                content="Demo: the laboratory count is ready for the team lead."
            ),
        )
    if (
        db.query(Comment)
        .filter(
            Comment.task_id == first_task.id,
            Comment.user_id == users[3].id,
            Comment.content == "Demo: please attach the signed hand-over sheet.",
        )
        .first()
        is None
    ):
        CommentService.create(
            db,
            first_task,
            users[3],
            CommentCreate(
                content="Demo: please attach the signed hand-over sheet."
            ),
        )

    seed_activity = (
        db.query(ActivityLog)
        .filter(
            ActivityLog.organization_id == organizations["school_nairobi"].id,
            ActivityLog.action == "demo_data_seeded",
            ActivityLog.description
            == "Local demo timetable and shared-core sample data is available.",
        )
        .first()
    )
    if seed_activity is None:
        ActivityLogService.log(
            db=db,
            organization_id=organizations["school_nairobi"].id,
            user_id=users[1].id,
            action="demo_data_seeded",
            target_type="organization",
            target_id=organizations["school_nairobi"].id,
            description="Local demo timetable and shared-core sample data is available.",
        )

    db.commit()


def main() -> None:
    assert_safe_seed_target()

    db = SessionLocal()
    try:
        before = _record_counts(db)
        seed_database(db)
        after = _record_counts(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    documentation = Path(__file__).with_name("SEED_DATA.md")
    documentation.write_text(render_seed_data_markdown(), encoding="utf-8")

    print("CYBREZ local demo seed completed. No records were deleted or reset.")
    print("Database table counts (before -> after):")
    for table_name in sorted(after):
        print(f"  {table_name}: {before[table_name]} -> {after[table_name]}")
    print(f"Account guide generated: {documentation}")


if __name__ == "__main__":
    main()
