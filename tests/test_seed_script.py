import pytest

from app.core.roles import Roles
from app.models.enums import OrganizationType, TaskStatus, UserRole
from app.models.project import Project
from app.models.school_assignment import (
    SchoolAssignment,
    SchoolSubmission,
    SchoolSubmissionVersion,
)
from app.models.school_course import SchoolCourse
from app.models.school_course_enrollment import SchoolCourseEnrollment
from app.models.hotel import HotelBooking, HotelOrder, HotelRoom
from app.models.logistics import Delivery, LogisticsVehicle
from app.models.restaurant import MenuItem, RestaurantOrder, RestaurantTable
from app.models.school_student import SchoolRegistration
from app.models.shared_core import Announcement
from app.models.staff_request import StaffRequest
from app.models.task import Task
from app.models.user import User
import seed
from seed import (
    ACCOUNT_MANIFEST,
    ORGANIZATION_SPECS,
    render_seed_data_markdown,
    validate_seed_target,
)


def test_seed_manifest_documents_fifty_example_accounts_and_all_roles():
    assert len(ACCOUNT_MANIFEST) == 50
    assert len({account["email"] for account in ACCOUNT_MANIFEST}) == 50
    assert all(str(account["email"]).endswith("@example.com") for account in ACCOUNT_MANIFEST)
    assert {account["user_role"] for account in ACCOUNT_MANIFEST} == {
        role.value for role in UserRole
    }

    membership_roles = {
        membership["role"]
        for account in ACCOUNT_MANIFEST
        for membership in account["memberships"]
    }
    assert membership_roles == {
        Roles.OWNER,
        Roles.ADMIN,
        Roles.MANAGER,
        Roles.EMPLOYEE,
        Roles.VIEWER,
        Roles.STUDENT,
    }
    accepted_account = ACCOUNT_MANIFEST[47]
    assert any(
        membership["organization_key"] == "school_nairobi"
        and membership["role"] == Roles.EMPLOYEE
        for membership in accepted_account["memberships"]
    )
    student_account = ACCOUNT_MANIFEST[35]
    assert any(
        membership["organization_key"] == "school_nairobi"
        and membership["role"] == Roles.STUDENT
        for membership in student_account["memberships"]
    )
    assert "private assignment submissions" in student_account["purpose"]
    markdown = render_seed_data_markdown()
    assert "pending invitation to CYBREZ Demo School Nairobi" in markdown
    assert "expired invitation to CYBREZ Demo School Nairobi" in markdown
    assert {organization["type"] for organization in ORGANIZATION_SPECS} == {
        organization_type.value for organization_type in OrganizationType
    }

    assert sum(line.startswith("| demo.user") for line in markdown.splitlines()) == 50


def test_seed_target_rejects_non_local_database():
    with pytest.raises(RuntimeError, match="localhost"):
        validate_seed_target(
            "postgresql+psycopg://user:pass@db.example.com/cybrez",
            debug=True,
            environment_modes=["development"],
        )


def test_seed_target_rejects_production_even_if_host_is_local():
    with pytest.raises(RuntimeError, match="production or staging"):
        validate_seed_target(
            "postgresql+psycopg://user:pass@localhost/cybrez",
            debug=True,
            environment_modes=["production"],
        )


def test_seed_target_requires_explicit_non_production_mode_when_debug_is_off():
    database_url = "postgresql+psycopg://user:pass@localhost/cybrez"
    with pytest.raises(RuntimeError, match="APP_ENV=development"):
        validate_seed_target(database_url, debug=False, environment_modes=[])

    validate_seed_target(
        database_url,
        debug=False,
        environment_modes=["development"],
    )


def test_seed_creates_a_student_assignment_and_submission(db, monkeypatch, tmp_path):
    from app.services.file_storage import LocalFileStorage

    monkeypatch.setattr(
        seed,
        "LocalFileStorage",
        lambda _root: LocalFileStorage(tmp_path),
    )
    seed.seed_database(db)
    seed.seed_database(db)

    student = db.query(User).filter(User.email == "demo.user36@example.com").one()
    course = (
        db.query(SchoolCourse)
        .filter(SchoolCourse.name == "Environmental Science")
        .one()
    )
    enrollment = (
        db.query(SchoolCourseEnrollment)
        .filter(
            SchoolCourseEnrollment.course_id == course.id,
            SchoolCourseEnrollment.student_id == student.public_id,
        )
        .one()
    )
    assignment = (
        db.query(SchoolAssignment)
        .filter(
            SchoolAssignment.course_id == course.id,
            SchoolAssignment.title == "Demo: Environmental Science Lab Report",
        )
        .one()
    )
    submission = (
        db.query(SchoolSubmission)
        .filter(
            SchoolSubmission.assignment_id == assignment.id,
            SchoolSubmission.student_id == student.public_id,
        )
        .one()
    )
    assert enrollment is not None
    assert submission.versions[0].original_filename == (
        "environmental-science-report.txt"
    )
    # The second run added nothing.
    assert db.query(HotelRoom).count() == 6
    assert db.query(HotelBooking).count() == 5
    assert db.query(HotelOrder).count() == 3
    assert db.query(MenuItem).count() == 8
    assert db.query(RestaurantTable).count() == 5
    # One from a hotel room, on the room bill.
    assert db.query(RestaurantOrder).count() == 4
    assert db.query(RestaurantOrder).filter_by(on_room_bill=True).count() == 1
    assert db.query(LogisticsVehicle).count() == 3
    assert db.query(Delivery).count() == 5
    # A task and a request wait in the university, the hotel and logistics.
    assert db.query(StaffRequest).filter_by(status="waiting").count() == 4
    assert (
        db.query(Task).filter_by(status=TaskStatus.review)
        .filter(Task.title.in_([
            "Demo: Update the reading list",
            "Demo: Check the group booking",
            "Demo: Test the new route",
        ])).count() == 3
    )
    # Their projects belong to a department, so its head can manage them.
    assert db.query(Project).filter(Project.organization_unit_id.isnot(None)).count() == 4
    registrations = {
        status for (status,) in db.query(SchoolRegistration.status)
    }
    assert registrations == {"submitted", "approved"}
    assert db.query(Announcement).count() == 3
    assert db.query(SchoolAssignment).count() == 1
    assert db.query(SchoolSubmission).count() == 1
    assert db.query(SchoolSubmissionVersion).count() == 1
    assert len(list(tmp_path.iterdir())) == 1
