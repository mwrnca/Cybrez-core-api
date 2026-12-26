import logging
from decimal import Decimal

import httpx
import pytest

from app.api.v1.endpoints import school_assignments
from app.config.settings import settings
from app.services import ai_writing_check_service
from app.services.ai_writing_check_service import (
    AiWritingCheckError,
    AiWritingCheckResult,
    HttpAiWritingCheckProvider,
)
from app.services.file_storage import LocalFileStorage
from tests.test_school_assignments import (
    add_student,
    create_assignment,
    enroll,
    login,
    register_user,
    setup_school,
)


class FakeProvider:
    def __init__(self, error=False):
        self.error = error
        self.texts = []

    def check(self, text):
        self.texts.append(text)
        if self.error:
            raise AiWritingCheckError("The AI-writing check failed.")
        return AiWritingCheckResult("fake.example", Decimal("42.00"))


@pytest.fixture
def school(client, many_accounts, monkeypatch, tmp_path):
    monkeypatch.setattr(school_assignments, "storage", LocalFileStorage(tmp_path))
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
    assignment = create_assignment(
        client, organization_id, course["public_id"], owner_headers
    ).json()
    base = f"/api/v1/organizations/{organization_id}/school"
    return {
        "organization_id": organization_id,
        "base": base,
        "course": f"{base}/courses/{course['public_id']}",
        "submit": f"{base}/assignments/{assignment['public_id']}/submissions",
        "reports": f"{base}/assignments/{assignment['public_id']}/integrity-reports",
        "owner": owner_headers,
        "student": student_headers,
    }


def submit(client, school, **declaration):
    return client.post(
        school["submit"],
        data=declaration,
        files={"file": ("answer.txt", b"my private essay", "text/plain")},
        headers=school["student"],
    )


def add_member(client, school, email, role):
    user = register_user(client, email, role)
    response = client.post(
        f"/api/v1/organizations/{school['organization_id']}/members",
        json={"user_id": user["public_id"], "role": role},
        headers=school["owner"],
    )
    assert response.status_code == 201, response.text
    return user, login(client, email)


def use_provider(monkeypatch, provider):
    monkeypatch.setattr(
        ai_writing_check_service, "get_ai_writing_check_provider", lambda: provider
    )


def enable_check(client, school):
    response = client.put(
        f"{school['base']}/ai-policy",
        json={"approved_tools": [], "ai_writing_check_enabled": True},
        headers=school["owner"],
    )
    assert response.status_code == 200, response.text


def test_ai_policy_defaults_to_no_tools_and_check_off(client, school):
    policy = client.get(f"{school['base']}/ai-policy", headers=school["student"])
    assert policy.status_code == 200
    assert policy.json()["approved_tools"] == []
    assert policy.json()["ai_writing_check_enabled"] is False
    assert policy.json()["ai_writing_check_available"] is False
    assert "unreliable" in policy.json()["ai_writing_check_notice"]


def test_only_school_admins_change_the_school_ai_policy(client, school):
    url = f"{school['base']}/ai-policy"
    body = {"approved_tools": [" Grammarly ", "grammarly", "", "Claude"]}
    _, admin = add_member(client, school, "admin@example.com", "admin")
    saved = client.put(url, json=body, headers=admin)
    assert saved.status_code == 200, saved.text
    assert saved.json()["approved_tools"] == ["Grammarly", "Claude"]
    seen = client.get(url, headers=school["student"]).json()
    assert seen["approved_tools"] == ["Grammarly", "Claude"]

    denied = [school["student"]]
    for role in ("manager", "employee", "viewer"):
        denied.append(add_member(client, school, f"{role}@example.com", role)[1])
    for headers in denied:
        assert client.put(url, json=body, headers=headers).status_code == 403

    register_user(client, "stranger@example.com", "Stranger")
    stranger = login(client, "stranger@example.com")
    assert client.get(url, headers=stranger).status_code == 403


def test_only_course_staff_set_the_course_policy(client, school):
    lecturer, lecturer_headers = add_member(
        client, school, "lecturer@example.com", "employee"
    )
    _, other_headers = add_member(client, school, "other@example.com", "employee")
    changed = client.put(
        school["course"],
        json={"lecturer_id": lecturer["public_id"]},
        headers=school["owner"],
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["ai_policy"] == "not_set"

    body = {"ai_policy": "allowed_with_disclosure", "ai_policy_note": "Ideas only."}
    url = f"{school['course']}/ai-policy"
    for headers in (other_headers, school["student"]):
        assert client.put(url, json=body, headers=headers).status_code == 403
    assert client.put(url, json=body, headers=lecturer_headers).status_code == 200
    bad = client.put(url, json={"ai_policy": "maybe"}, headers=lecturer_headers)
    assert bad.status_code == 422

    courses = client.get(f"{school['base']}/courses", headers=school["student"])
    assert courses.json()[0]["ai_policy"] == "allowed_with_disclosure"
    assert courses.json()[0]["ai_policy_note"] == "Ideas only."


def test_submission_needs_a_consistent_declaration(client, school):
    assert submit(client, school).status_code == 422
    assert submit(client, school, ai_used="true").status_code == 422
    assert (
        submit(client, school, ai_used="false", ai_tools_used="Claude").status_code
        == 422
    )
    client.put(
        f"{school['course']}/ai-policy",
        json={"ai_policy": "not_allowed"},
        headers=school["owner"],
    )
    # Honest disclosure is accepted, not punished automatically.
    accepted = submit(
        client,
        school,
        ai_used="true",
        ai_tools_used=["Claude", "Grammarly"],
        ai_usage_note="Checked my spelling.",
    )
    assert accepted.status_code == 201, accepted.text
    client.put(
        f"{school['course']}/ai-policy",
        json={"ai_policy": "allowed"},
        headers=school["owner"],
    )
    roster = client.get(school["submit"], headers=school["owner"]).json()
    version = roster[0]["latest_version"]
    assert version["ai_used"] is True
    assert version["ai_tools_used"] == ["Claude", "Grammarly"]
    assert version["ai_usage_note"] == "Checked my spelling."
    assert version["ai_policy_at_submission"] == "not_allowed"


def test_ai_check_is_off_unless_both_server_and_school_enable_it(
    client, school, monkeypatch
):
    assert submit(client, school, ai_used="false").status_code == 201
    report = client.get(school["reports"], headers=school["owner"]).json()[0]
    assert report["ai_check_score_percent"] is None
    url = f"{school['base']}/integrity-reports/{report['public_id']}/ai-writing-check"

    enable_check(client, school)
    assert client.post(url, headers=school["owner"]).status_code == 409

    client.put(
        f"{school['base']}/ai-policy",
        json={"ai_writing_check_enabled": False},
        headers=school["owner"],
    )
    provider = FakeProvider()
    use_provider(monkeypatch, provider)
    assert client.post(url, headers=school["owner"]).status_code == 409
    assert provider.texts == []


def test_ai_check_is_staff_only_and_never_changes_the_review_or_grade(
    client, school, monkeypatch
):
    provider = FakeProvider()
    use_provider(monkeypatch, provider)
    enable_check(client, school)
    assert submit(client, school, ai_used="false").status_code == 201
    assert provider.texts == []  # Submitting alone sends nothing.
    report = client.get(school["reports"], headers=school["owner"]).json()[0]
    url = f"{school['base']}/integrity-reports/{report['public_id']}/ai-writing-check"

    _, viewer = add_member(client, school, "viewer@example.com", "viewer")
    register_user(client, "stranger@example.com", "Stranger")
    for headers in (school["student"], viewer, login(client, "stranger@example.com")):
        assert client.post(url, headers=headers).status_code == 403
    assert provider.texts == []

    checked = client.post(url, headers=school["owner"])
    assert checked.status_code == 200, checked.text
    assert provider.texts == ["my private essay"]
    assert checked.json()["ai_check_score_percent"] == "42.00"
    assert checked.json()["review_status"] == "needs_human_review"
    assert "not proof" in checked.json()["ai_check_notice"]
    mine = client.get(
        school["submit"].replace("submissions", "my-submission"),
        headers=school["student"],
    ).json()
    assert mine["grade"] is None
    assert "42.00" not in str(mine)

    use_provider(monkeypatch, FakeProvider(error=True))
    assert client.post(url, headers=school["owner"]).status_code == 502


def test_provider_configuration_is_off_by_default_and_needs_https(monkeypatch):
    get_provider = ai_writing_check_service.get_ai_writing_check_provider
    assert type(settings).model_fields["AI_WRITING_CHECK_PROVIDER"].default == "off"
    monkeypatch.setattr(settings, "AI_WRITING_CHECK_PROVIDER", "http")
    monkeypatch.setattr(settings, "AI_WRITING_CHECK_API_KEY", "key")
    monkeypatch.setattr(settings, "AI_WRITING_CHECK_URL", "http://check.example")
    assert get_provider() is None
    monkeypatch.setattr(settings, "AI_WRITING_CHECK_URL", "https://check.example")
    assert get_provider() is not None
    monkeypatch.setattr(settings, "AI_WRITING_CHECK_PROVIDER", "off")
    assert get_provider() is None


@pytest.mark.parametrize("payload", [{}, {"score": 3}, {"score": "high"}, []])
def test_http_provider_rejects_bad_answers_without_logging_the_text(
    monkeypatch, caplog, payload
):
    request = httpx.Request("POST", "https://check.example")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: httpx.Response(200, json=payload, request=request),
    )
    provider = HttpAiWritingCheckProvider("https://check.example", "key", 5)
    with caplog.at_level(logging.DEBUG), pytest.raises(AiWritingCheckError):
        provider.check("private student text")
    assert "private student text" not in caplog.text


def test_http_provider_reads_the_score(monkeypatch):
    request = httpx.Request("POST", "https://check.example")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: httpx.Response(
            200, json={"score": 0.256}, request=request
        ),
    )
    result = HttpAiWritingCheckProvider("https://check.example", "key", 5).check("x")
    assert result.score_percent == Decimal("25.60")
    assert result.provider == "check.example"


def test_damaged_documents_can_still_be_submitted(client, school):
    import io
    import zipfile

    course_id = school["course"].rsplit("/", 1)[-1]
    assignment = client.post(
        f"{school['base']}/courses/{course_id}/assignments",
        json={
            "title": "Any file",
            "instructions": "Upload.",
            "due_at": "2099-01-01T00:00:00Z",
            "allowed_file_types": ["docx", "pdf"],
            "max_file_size_bytes": 100000,
        },
        headers=school["owner"],
    ).json()
    broken = io.BytesIO()
    with zipfile.ZipFile(broken, "w") as archive:
        archive.writestr("[Content_Types].xml", "<broken")
        archive.writestr("word/document.xml", "<broken")
    url = f"{school['base']}/assignments/{assignment['public_id']}"
    for name, data in (("a.docx", broken.getvalue()), ("a.pdf", b"%PDF-nonsense")):
        response = client.post(
            f"{url}/submissions",
            data={"ai_used": "false"},
            files={"file": (name, data)},
            headers=school["student"],
        )
        assert response.status_code == 201, response.text
    reports = client.get(f"{url}/integrity-reports", headers=school["owner"]).json()
    assert {report["analysis_status"] for report in reports} == {"extraction_error"}


def test_docx_that_unpacks_too_large_is_rejected(client, school, monkeypatch):
    from tests.test_school_integrity_service import make_docx

    monkeypatch.setattr(school_assignments, "MAX_UNPACKED_DOCX_BYTES", 100)
    with pytest.raises(school_assignments.HTTPException) as error:
        school_assignments._validate_file("a.docx", make_docx("hi"), [".docx"])
    assert error.value.status_code == 413
