"""The simple counts on the dashboard, and the first-time setup steps."""
from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session

from app.core.organization_access import has_role
from app.core.roles import Roles
from app.core.task_access import visible_tasks
from app.core.unit_access import leads_function
from app.models.enums import TaskStatus
from app.models.hotel import HotelBooking, HotelRoom, HotelRoomType
from app.models.invitation import Invitation
from app.models.logistics import Delivery, LogisticsDriver, LogisticsVehicle
from app.models.membership import Membership
from app.models.organization_unit import OrganizationUnit
from app.models.organization import Organization
from app.models.project import Project
from app.models.restaurant import MenuItem, RestaurantOrder, RestaurantTable
from app.models.school_course import SchoolCourse
from app.models.school_event import SchoolEvent
from app.models.school_room import SchoolRoom
from app.models.school_schedule import SchoolSchedule
from app.models.shared_core import OrganizationEvent, SetupChecklistDismissal
from app.models.task import Task
from app.models.user import User
from app.services.calendar_service import in_semester, my_classes


def _number(key: str, label: str, value: int) -> dict:
    return {"key": key, "label": label, "value": value}


def _school_numbers(db, organization, membership, user, today) -> list[dict]:
    classes = (
        db.query(SchoolSchedule)
        .join(SchoolCourse, SchoolSchedule.course_id == SchoolCourse.id)
        .filter(
            SchoolSchedule.organization_id == organization.public_id,
            SchoolSchedule.weekday == today.weekday(),
            in_semester(today),
        )
    )
    if not has_role(membership, Roles.ADMIN):
        classes = classes.filter(my_classes(user))
    return [_number("classes_today", "Classes today", classes.count())]


def _hotel_numbers(db, organization, membership, user, today) -> list[dict]:
    bookings = db.query(HotelBooking).filter(
        HotelBooking.organization_id == organization.public_id
    )
    to_prepare = db.query(HotelRoom).filter(
        HotelRoom.organization_id == organization.public_id,
        HotelRoom.housekeeping_status != "ready",
    )
    return [
        _number(
            "rooms_booked",
            "Rooms booked tonight",
            bookings.filter(
                HotelBooking.status.in_(["booked", "checked_in"]),
                HotelBooking.check_in <= today,
                HotelBooking.check_out > today,
            ).count(),
        ),
        _number(
            "arrivals_today",
            "Arrivals today",
            bookings.filter(
                HotelBooking.status == "booked", HotelBooking.check_in == today
            ).count(),
        ),
        _number("rooms_to_prepare", "Rooms to prepare", to_prepare.count()),
    ]


def _logistics_numbers(db, organization, membership, user, today) -> list[dict]:
    deliveries = db.query(Delivery).filter(
        Delivery.organization_id == organization.public_id
    )
    if not has_role(membership, Roles.MANAGER) and not leads_function(
        db, organization.public_id, user.public_id, "dispatch"
    ):
        deliveries = deliveries.filter(Delivery.driver_id == user.public_id)

    def count(*statuses: str) -> int:
        return deliveries.filter(Delivery.status.in_(statuses)).count()

    return [
        _number(
            "deliveries_in_progress",
            "Deliveries in progress",
            count("picked_up", "in_transit"),
        ),
        _number(
            "deliveries_to_start", "Deliveries to start", count("pending", "assigned")
        ),
    ]


def _restaurant_numbers(db, organization, membership, user, today) -> list[dict]:
    orders = db.query(RestaurantOrder).filter(
        RestaurantOrder.organization_id == organization.public_id
    )
    start = datetime.combine(today, time.min).astimezone()
    return [
        _number(
            "orders_in_kitchen",
            "Orders in the kitchen",
            orders.filter(RestaurantOrder.status.in_(["new", "cooking"])).count(),
        ),
        _number(
            "orders_ready",
            "Ready to bring",
            orders.filter(RestaurantOrder.status == "ready").count(),
        ),
        _number(
            "orders_today",
            "Orders today",
            orders.filter(
                RestaurantOrder.created_at >= start,
                RestaurantOrder.status != "cancelled",
            ).count(),
        ),
    ]


# Each organization type can add its own numbers.
TYPE_NUMBERS = {
    "school": _school_numbers,
    "hotel": _hotel_numbers,
    "logistics": _logistics_numbers,
    "restaurant": _restaurant_numbers,
}


def _exists(db: Session, model, organization: Organization) -> bool:
    return (
        db.query(model.id)
        .filter(
            model.organization_id == organization.public_id,
            *([model.deleted_at.is_(None)] if hasattr(model, "deleted_at") else []),
        )
        .first()
        is not None
    )


# Extra setup steps per organization type: (key, title, table, page).
TYPE_SETUP_STEPS = {
    "school": [
        ("room", "Add a classroom", SchoolRoom, "school"),
        ("course", "Add a course", SchoolCourse, "school"),
        ("class", "Add a class to the timetable", SchoolSchedule, "school"),
    ],
    "hotel": [
        ("room_type", "Add a room type", HotelRoomType, "hotel"),
        ("room", "Add a room", HotelRoom, "hotel"),
        ("booking", "Make your first booking", HotelBooking, "hotel"),
    ],
    "logistics": [
        ("vehicle", "Add a vehicle", LogisticsVehicle, "logistics"),
        ("driver", "Choose a driver", LogisticsDriver, "logistics"),
        ("delivery", "Add your first delivery", Delivery, "logistics"),
    ],
    "restaurant": [
        ("dish", "Add a dish to the menu", MenuItem, "restaurant"),
        ("table", "Add a table with its QR code", RestaurantTable, "restaurant"),
        ("order", "Receive your first order", RestaurantOrder, "restaurant"),
    ],
}


class OrganizationDashboardService:
    @staticmethod
    def get_numbers(
        db: Session,
        organization: Organization,
        membership: Membership,
        user: User,
    ) -> dict:
        now = datetime.now().astimezone()
        today = now.date()
        start_of_today = datetime.combine(today, time.min, tzinfo=now.tzinfo)

        # Same rule as the task pages.
        open_tasks = (
            db.query(Task)
            .join(Project, Task.project_id == Project.id)
            .filter(
                Project.organization_id == organization.public_id,
                Project.deleted_at.is_(None),
                Task.deleted_at.is_(None),
                Task.is_archived.is_(False),
                Task.status != TaskStatus.done,
                visible_tasks(db, user),
            )
        )

        in_a_week = now + timedelta(days=7)
        upcoming_events = (
            db.query(OrganizationEvent)
            .filter(
                OrganizationEvent.organization_id == organization.public_id,
                OrganizationEvent.starts_at >= now,
                OrganizationEvent.starts_at < in_a_week,
            )
            .count()
        )
        if organization.organization_type == "school":
            upcoming_events += (
                db.query(SchoolEvent)
                .filter(
                    SchoolEvent.organization_id == organization.public_id,
                    SchoolEvent.event_date.between(today, in_a_week.date()),
                )
                .count()
            )

        numbers = TYPE_NUMBERS.get(organization.organization_type)
        return {
            "open_tasks": open_tasks.count(),
            "overdue_tasks": open_tasks.filter(
                Task.due_date < start_of_today
            ).count(),
            "upcoming_events": upcoming_events,
            "type_numbers": (
                numbers(db, organization, membership, user, today) if numbers else []
            ),
        }

    @staticmethod
    def get_setup(db: Session, organization: Organization) -> dict:
        base = f"/organizations/{organization.public_id}"
        members = (
            db.query(Membership)
            .filter(Membership.organization_id == organization.public_id)
            .count()
        )
        has_task = (
            db.query(Task.id)
            .join(Project, Task.project_id == Project.id)
            .filter(Project.organization_id == organization.public_id)
            .first()
            is not None
        )
        steps = [
            ("description", "Describe your organization", bool(organization.description), base),
            (
                "departments",
                "Set up your departments",
                _exists(db, OrganizationUnit, organization),
                f"{base}/units",
            ),
            (
                "members",
                "Invite your first member",
                members > 1 or _exists(db, Invitation, organization),
                f"{base}/invitations",
            ),
        ]
        steps += [
            (key, title, _exists(db, model, organization), f"{base}/{page}")
            for key, title, model, page in TYPE_SETUP_STEPS.get(
                organization.organization_type, []
            )
        ]
        steps += [
            ("project", "Create a project", _exists(db, Project, organization), f"{base}/projects"),
            ("task", "Add a task to a project", has_task, f"{base}/projects"),
        ]
        return {
            "dismissed": db.get(SetupChecklistDismissal, organization.public_id)
            is not None,
            "steps": [
                {"key": key, "title": title, "done": done, "path": path}
                for key, title, done, path in steps
            ],
        }
