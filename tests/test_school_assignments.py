from datetime import datetime, timedelta, timezone

import pytest

from app.api.v1.endpoints import school_assignments
from app.services.file_storage import LocalFileStorage


def register_user(client, email, full_name):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": full_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "password123"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def setup_school(client, owner_email="owner@example.com"):
    owner = register_user(client, owner_email, "Owner")
    owner_headers = login(client, owner_email)
    school = client.post(
        "/api/v1/organizations",
        json={
            "name": f"Assignment School {owner_email.split('@')[0]}",
            "organization_type": "school",
        },
        headers=owner_headers,
    )
    assert school.status_code == 201, school.text
    organization_id = school.json()["public_id"]

    course = client.post(
        f"/api/v1/organizations/{organization_id}/school/courses",
        json={"name": "Biology", "lecturer_id": owner["public_id"]},
        headers=owner_headers,
    )
    assert course.status_code == 201, course.text
    return owner, owner_headers, organization_id, course.json()


def add_student(client, organization_id, email):
    student = register_user(client, email, email.split("@")[0])
    owner = client.post("/api/v1/auth/login", data={
        "username": "owner@example.com",
        "password": "password123",
    })
    owner_headers = {"Authorization": f"Bearer {owner.json()['access_token']}"}
    member = client.post(
        f"/api/v1/organizations/{organization_id}/members",
        json={"user_id": student["public_id"], "role": "student"},
        headers=owner_headers,
    )
    assert member.status_code == 201, member.text
    return student, login(client, email)


def enroll(client, organization_id, course_id, student_id, headers):
    response = client.post(
        f"/api/v1/organizations/{organization_id}/school/courses/"
        f"{course_id}/students",
        json={"student_id": student_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def create_assignment(
    client,
    organization_id,
    course_id,
    headers,
    due_at=None,
    max_size=1000,
):
    return client.post(
        f"/api/v1/organizations/{organization_id}/school/courses/"
        f"{course_id}/assignments",
        json={
            "title": "Lab report",
            "instructions": "Explain the results.",
            "due_at": (due_at or datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "allowed_file_types": ["txt"],
            "max_file_size_bytes": max_size,
        },
        headers=headers,
    )


@pytest.fixture
def temporary_upload_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(
        school_assignments,
        "storage",
        LocalFileStorage(tmp_path),
    )
    return tmp_path


def test_students_submit_and_resubmit_private_versioned_files(
    client,
    temporary_upload_storage,
):
    owner, owner_headers, organization_id, course = setup_school(client)
    student, student_headers = add_student(
        client, organization_id, "student@example.com"
    )
    enroll(
        client,
        organization_id,
        course["public_id"],
        student["public_id"],
        owner_headers,
    )
    assignment = create_assignment(
        client, organization_id, course["public_id"], owner_headers
    )
    assert assignment.status_code == 201, assignment.text
    assignment_id = assignment.json()["public_id"]
    base = f"/api/v1/organizations/{organization_id}/school"
    url = f"{base}/assignments/{assignment_id}/submissions"

    first = client.post(
        url,
        data={"ai_used": "false"},
        files={"file": ("../unsafe name.txt", b"first version", "text/plain")},
        headers=student_headers,
    )
    assert first.status_code == 201, first.text
    assert first.json()["submission_status"] == "submitted"
    assert first.json()["versions"][0]["version_number"] == 1
    first_version = first.json()["versions"][0]["public_id"]
    stored_files = list(temporary_upload_storage.iterdir())
    assert len(stored_files) == 1
    assert stored_files[0].name != "../unsafe name.txt"

    second = client.post(
        url,
        data={"ai_used": "false"},
        files={"file": ("final.txt", b"second version", "text/plain")},
        headers=student_headers,
    )
    assert second.status_code == 201, second.text
    assert [version["version_number"] for version in second.json()["versions"]] == [
        1,
        2,
    ]

    download = client.get(
        f"{base}/submissions/{second.json()['public_id']}/versions/{first_version}/file",
        headers=student_headers,
    )
    assert download.status_code == 200
    assert download.content == b"first version"

    feedback = client.patch(
        f"{base}/submissions/{second.json()['public_id']}/feedback",
        json={"feedback": "Good work.", "grade": 91.5},
        headers=owner_headers,
    )
    assert feedback.status_code == 200, feedback.text
    own_submission = client.get(
        f"{base}/assignments/{assignment_id}/my-submission",
        headers=student_headers,
    )
    assert own_submission.status_code == 200
    assert own_submission.json()["feedback"] == "Good work."
    assert own_submission.json()["grade"] == "91.50"


def test_submissions_are_hidden_from_other_students_and_other_schools(
    client,
    temporary_upload_storage,
):
    _, owner_headers, organization_id, course = setup_school(client)
    student, student_headers = add_student(
        client, organization_id, "student@example.com"
    )
    other_student, other_student_headers = add_student(
        client, organization_id, "other-student@example.com"
    )
    for member in (student, other_student):
        enroll(
            client,
            organization_id,
            course["public_id"],
            member["public_id"],
            owner_headers,
        )
    assignment = create_assignment(
        client, organization_id, course["public_id"], owner_headers
    ).json()
    base = f"/api/v1/organizations/{organization_id}/school"
    submission = client.post(
        f"{base}/assignments/{assignment['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("answer.txt", b"private answer", "text/plain")},
        headers=student_headers,
    ).json()
    version_id = submission["versions"][0]["public_id"]
    integrity_reports = client.get(
        f"{base}/assignments/{assignment['public_id']}/integrity-reports",
        headers=owner_headers,
    )
    assert integrity_reports.status_code == 200
    assert len(integrity_reports.json()) == 1
    report_id = integrity_reports.json()[0]["public_id"]

    other_own_submission = client.get(
        f"{base}/assignments/{assignment['public_id']}/my-submission",
        headers=other_student_headers,
    )
    assert other_own_submission.status_code == 200
    assert other_own_submission.json() is None
    hidden_list = client.get(
        f"{base}/assignments/{assignment['public_id']}/submissions",
        headers=other_student_headers,
    )
    assert hidden_list.status_code == 403
    hidden_file = client.get(
        f"{base}/submissions/{submission['public_id']}/versions/{version_id}/file",
        headers=other_student_headers,
    )
    assert hidden_file.status_code == 403
    hidden_reports = client.get(
        f"{base}/assignments/{assignment['public_id']}/integrity-reports",
        headers=other_student_headers,
    )
    assert hidden_reports.status_code == 403

    outsider, outsider_headers = add_student(
        client, organization_id, "not-enrolled@example.com"
    )
    denied = client.get(
        f"{base}/assignments/{assignment['public_id']}/my-submission",
        headers=outsider_headers,
    )
    assert denied.status_code == 403
    nonmember_email = "nonmember@example.com"
    register_user(client, nonmember_email, "Nonmember")
    nonmember_headers = login(client, nonmember_email)
    nonmember_submission = client.get(
        f"{base}/assignments/{assignment['public_id']}/my-submission",
        headers=nonmember_headers,
    )
    assert nonmember_submission.status_code == 403
    nonmember_file = client.get(
        f"{base}/submissions/{submission['public_id']}/versions/{version_id}/file",
        headers=nonmember_headers,
    )
    assert nonmember_file.status_code == 403
    nonmember_reports = client.get(
        f"{base}/assignments/{assignment['public_id']}/integrity-reports",
        headers=nonmember_headers,
    )
    assert nonmember_reports.status_code == 403

    other_school = client.post(
        "/api/v1/organizations",
        json={"name": "Second School", "organization_type": "school"},
        headers=nonmember_headers,
    )
    assert other_school.status_code == 201, other_school.text
    other_organization_id = other_school.json()["public_id"]
    other_school_access = client.get(
        f"/api/v1/organizations/{other_organization_id}/school/"
        f"assignments/{assignment['public_id']}/my-submission",
        headers=nonmember_headers,
    )
    assert other_school_access.status_code == 404
    other_school_file = client.get(
        f"/api/v1/organizations/{other_organization_id}/school/submissions/"
        f"{submission['public_id']}/versions/{version_id}/file",
        headers=nonmember_headers,
    )
    assert other_school_file.status_code == 404
    other_school_reports = client.get(
        f"/api/v1/organizations/{other_organization_id}/school/"
        f"assignments/{assignment['public_id']}/integrity-reports",
        headers=nonmember_headers,
    )
    assert other_school_reports.status_code == 404


def test_integrity_compares_same_assignment_and_earlier_school_work_and_can_be_reviewed(
    client,
    temporary_upload_storage,
):
    _, owner_headers, organization_id, course = setup_school(client)
    first_student, first_headers = add_student(
        client, organization_id, "first@example.com"
    )
    second_student, second_headers = add_student(
        client, organization_id, "second@example.com"
    )
    for student in (first_student, second_student):
        enroll(
            client,
            organization_id,
            course["public_id"],
            student["public_id"],
            owner_headers,
        )

    text = (
        b"This carefully prepared laboratory report explains the observed "
        b"results and describes the measurement process in detail."
    )
    assignment_one = create_assignment(
        client,
        organization_id,
        course["public_id"],
        owner_headers,
    ).json()
    base = f"/api/v1/organizations/{organization_id}/school"
    for headers in (first_headers, second_headers):
        submitted = client.post(
            f"{base}/assignments/{assignment_one['public_id']}/submissions",
            data={"ai_used": "false"},
            files={"file": ("report.txt", text, "text/plain")},
            headers=headers,
        )
        assert submitted.status_code == 201, submitted.text

    same_assignment_reports = client.get(
        f"{base}/assignments/{assignment_one['public_id']}/integrity-reports",
        headers=owner_headers,
    )
    assert same_assignment_reports.status_code == 200
    same_assignment_report = next(
        report
        for report in same_assignment_reports.json()
        if report["student_id"] == second_student["public_id"]
    )
    assert same_assignment_report["similarity_percent"] == "100.00"
    assert same_assignment_report["matching_scope"] == "same_assignment"
    assert same_assignment_report["review_status"] == "needs_human_review"
    assert same_assignment_report["matching_passages"]
    assert "first@example.com" not in str(same_assignment_report)

    assignment_two = create_assignment(
        client,
        organization_id,
        course["public_id"],
        owner_headers,
    ).json()
    earlier_school_submission = client.post(
        f"{base}/assignments/{assignment_two['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("report.txt", text, "text/plain")},
        headers=first_headers,
    )
    assert earlier_school_submission.status_code == 201
    prior_work_reports = client.get(
        f"{base}/assignments/{assignment_two['public_id']}/integrity-reports",
        headers=owner_headers,
    )
    prior_work_report = prior_work_reports.json()[0]
    assert prior_work_report["similarity_percent"] == "100.00"
    assert prior_work_report["matching_scope"] == "earlier_school_submission"

    reviewed = client.patch(
        f"{base}/integrity-reports/{prior_work_report['public_id']}",
        json={
            "review_status": "reviewed",
            "review_note": "Compared the highlighted passage manually.",
        },
        headers=owner_headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["review_status"] == "reviewed"
    assert reviewed.json()["review_note"] == "Compared the highlighted passage manually."

    dismissed = client.patch(
        f"{base}/integrity-reports/{same_assignment_report['public_id']}",
        json={"review_status": "dismissed"},
        headers=owner_headers,
    )
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["review_status"] == "dismissed"


def test_assignments_report_missing_late_and_reject_invalid_or_oversized_uploads(
    client,
    temporary_upload_storage,
):
    _, owner_headers, organization_id, course = setup_school(client)
    student, student_headers = add_student(
        client, organization_id, "student@example.com"
    )
    enroll(
        client,
        organization_id,
        course["public_id"],
        student["public_id"],
        owner_headers,
    )
    overdue = create_assignment(
        client,
        organization_id,
        course["public_id"],
        owner_headers,
        due_at=datetime.now(timezone.utc) - timedelta(days=1),
        max_size=4,
    ).json()
    base = f"/api/v1/organizations/{organization_id}/school"
    missing = client.get(
        f"{base}/courses/{course['public_id']}/assignments",
        headers=student_headers,
    )
    assert missing.status_code == 200
    assert missing.json()[0]["submission_status"] == "missing"

    too_large = client.post(
        f"{base}/assignments/{overdue['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("large.txt", b"12345", "text/plain")},
        headers=student_headers,
    )
    assert too_large.status_code == 413
    wrong_type = client.post(
        f"{base}/assignments/{overdue['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("wrong.txt", b"\x00bad", "text/plain")},
        headers=student_headers,
    )
    assert wrong_type.status_code == 415
    late = client.post(
        f"{base}/assignments/{overdue['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("late.txt", b"late", "text/plain")},
        headers=student_headers,
    )
    assert late.status_code == 201, late.text
    assert late.json()["submission_status"] == "late"
    closed_resubmission = client.post(
        f"{base}/assignments/{overdue['public_id']}/submissions",
        data={"ai_used": "false"},
        files={"file": ("again.txt", b"redo", "text/plain")},
        headers=student_headers,
    )
    assert closed_resubmission.status_code == 409

    staff_list = client.get(
        f"{base}/assignments/{overdue['public_id']}/submissions",
        headers=owner_headers,
    )
    assert staff_list.status_code == 200
    assert staff_list.json()[0]["submission_status"] == "late"
