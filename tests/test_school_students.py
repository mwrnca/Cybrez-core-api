"""Students: admission, programmes, semesters, registration and privacy."""
from datetime import timedelta

import pytest

from app.services.school_student_service import local_today
from tests.helpers import API, Team, make_user, ok
from tests.test_units import University, make_unit, place

pytestmark = pytest.mark.usefixtures("many_accounts")


def day(offset):
    return (local_today() + timedelta(days=offset)).isoformat()


def term(team, name="Semester 1", start=-10, end=80, opens=-5, closes=5, **values):
    return ok(team.call("owner", "post", "/school/terms", json={
        "name": name, "starts_on": day(start), "ends_on": day(end),
        "registration_opens_on": day(opens), "registration_closes_on": day(closes), **values,
    }))


class Uni(University):
    """One law student (ann) and one business student (ben)."""

    def __init__(self, client):
        super().__init__(client)
        ok(self.call("owner", "put", "", json={"name": "Uni", "school_level": "higher"}))
        self.registry = make_unit(self, "Registry", function="registry")
        ok(place(self, self.registry, "new", "head"))
        self.add("ann", make_user(client, "ann"), "student", unit_id=self.law)
        self.add("ben", make_user(client, "ben"), "student", unit_id=self.business)
        self.llb = ok(self.call("dean", "post", "/school/programmes", json={"name": "Bachelor of Laws", "years": 4, "unit_id": self.law}))["public_id"]
        self.courses = {
            code: ok(self.call("dean", "post", "/school/courses", json={
                "name": name, "code": code, "unit_id": self.law, "lecturer_id": self.users[who]["id"],
            }))["public_id"]
            for code, name, who in (("LAW 101", "Contract", "lecturer"), ("LAW 102", "Torts", "deputy"), ("LAW 201", "Tax", "deputy"))
        }
        for code, year, required in (("LAW 101", 1, True), ("LAW 102", 1, False), ("LAW 201", 2, True)):
            ok(self.call("dean", "put", f"/school/programmes/{self.llb}/courses/{self.courses[code]}", json={"year": year, "semester": 1, "is_required": required}))

    def student(self, who):
        return f"/school/students/{self.users[who]['id']}"

    def admit(self, who="ann", by="dean", number="LAW/001", **values):
        return ok(self.call(by, "patch", self.student(who), json={"admission_number": number, "programme_id": self.llb, "year": 1, "intake": "January 2026", **values}))

    def register(self, who, *codes):
        return self.call(who, "post", "/school/registration", json={"course_ids": [self.courses[c] for c in codes]})

    def assignment(self, code="LAW 101"):
        return ok(self.call("owner", "post", f"/school/courses/{self.courses[code]}/assignments", json={
            "title": "Essay", "instructions": "Write", "due_at": f"{day(5)}T10:00:00Z", "allowed_file_types": ["pdf"], "max_file_size_bytes": 100000,
        }))["public_id"]


@pytest.fixture
def uni(client):
    return Uni(client)


def test_a_new_student_has_a_record_to_complete(uni):
    record = ok(uni.call("dean", "get", uni.student("ann")))
    assert (record["unit_name"], record["admission_number"], record["is_complete"], record["status"]) == ("Law", None, False, "active")
    done = uni.admit()
    assert (done["is_complete"], done["programme_name"], done["year"]) == (True, "Bachelor of Laws", 1)
    # The number is unique in the school.
    same = uni.call("owner", "patch", uni.student("ben"), json={"admission_number": "LAW/001"})
    assert same.status_code == 409
    assert uni.call("dean", "patch", uni.student("ann"), json={"year": 9}).status_code == 400


def test_who_sees_and_changes_a_record(uni):
    uni.admit()
    seen = {who for who, code in uni.statuses("get", uni.student("ann")).items() if code == 200}
    assert seen == {"owner", "admin", "dean", "deputy", "new", "ann"}
    changed = {who for who in uni.users if uni.call(who, "patch", uni.student("ann"), json={"intake": "May"}).status_code == 200}
    assert changed == {"owner", "admin", "dean", "deputy", "new"}
    listed = [s["full_name"] for s in ok(uni.call("dean", "get", "/school/students"))]
    assert listed == ["ann"]
    assert {s["full_name"] for s in ok(uni.call("new", "get", "/school/students"))} == {"ann", "ben", "ustudent"}
    for who in ("lecturer", "ann", "manager"):
        assert uni.call(who, "get", "/school/students").status_code == 403


def test_moving_a_student(uni):
    assert uni.call("dean", "patch", uni.student("ann"), json={"unit_id": uni.business}).status_code == 403
    ok(uni.call("new", "patch", uni.student("ann"), json={"unit_id": uni.business}))
    assert uni.call("dean", "get", uni.student("ann")).status_code == 404
    mine = ok(uni.call("ann", "get", "/units/me"))
    assert [u["name"] for u in mine["units"]] == ["Business"]


def test_registration_from_start_to_timetable(uni):
    options = ok(uni.call("ann", "get", "/school/registration"))
    assert (options["can_register"], "not complete" in options["problem"]) == (False, True)
    uni.admit()
    assert "not open" in ok(uni.call("ann", "get", "/school/registration"))["problem"]
    now = term(uni, number=1)
    room = ok(uni.call("owner", "post", "/school/rooms", json={"name": "A1"}))["public_id"]
    ok(uni.call("owner", "post", "/school/schedules", json={
        "course_id": uni.courses["LAW 101"], "room_id": room, "term_id": now["public_id"],
        "weekday": local_today().weekday(), "start_time": "08:00", "end_time": "09:00",
    }))
    options = ok(uni.call("ann", "get", "/school/registration"))
    assert options["can_register"] is True
    assert [c["code"] for c in options["offered"]] == ["LAW 101", "LAW 102"]
    assert uni.register("ann", "LAW 102").status_code == 400  # LAW 101 is required.
    assert uni.register("ann", "LAW 101", "LAW 201").status_code == 400  # Year 2.
    first = ok(uni.register("ann", "LAW 101", "LAW 102"))
    assert first["status"] == "submitted"
    assert uni.register("ann", "LAW 101").status_code == 400
    # Nothing appears before the approval.
    assert ok(uni.call("ann", "get", "/school/courses")) == []
    assert ok(uni.call("ann", "get", "/school/schedules")) == []

    url = f"/school/registrations/{first['public_id']}"
    for who in ("lecturer", "bizdean", "publichead", "ann", "ben"):
        assert uni.call(who, "post", f"{url}/approve").status_code in (403, 404), who
    assert ok(uni.call("bizdean", "get", "/school/registrations")) == []
    assert len(ok(uni.call("dean", "get", "/school/registrations"))) == 1
    back = ok(uni.call("dean", "post", f"{url}/return", json={"note": "Only one"}))
    assert (back["status"], back["note"]) == ("returned", "Only one")
    ok(uni.register("ann", "LAW 101"))
    ok(uni.call("dean", "post", f"{url}/approve"))
    assert uni.call("dean", "post", f"{url}/approve").status_code == 409

    assert [c["code"] for c in ok(uni.call("ann", "get", "/school/courses"))] == ["LAW 101"]
    assignment = uni.assignment()
    home = ok(uni.call("ann", "get", "/school/student-home"))
    assert home["student"]["programme_name"] == "Bachelor of Laws"
    assert home["term"]["name"] == "Semester 1"
    assert [c["code"] for c in home["courses"]] == ["LAW 101"]
    assert [c["course_name"] for c in home["classes_today"]] == ["Contract"]
    assert [a["assignment_id"] for a in home["due"]] == [assignment]
    calendar = uni.call("ann", "get", f"{API}/calendar?start={day(0)}&end={day(21)}")
    assert calendar.text.count("Contract") >= 3
    assert uni.call("lecturer", "get", "/school/student-home").status_code == 403


def test_a_class_of_another_semester_is_not_shown(uni):
    uni.admit()
    old = term(uni, "Old", start=-200, end=-100, opens=-210, closes=-190)
    now = term(uni)
    room = ok(uni.call("owner", "post", "/school/rooms", json={"name": "A1"}))["public_id"]
    slot = {"course_id": uni.courses["LAW 101"], "room_id": room, "weekday": local_today().weekday(), "start_time": "08:00", "end_time": "09:00"}
    ok(uni.call("owner", "post", "/school/schedules", json={**slot, "term_id": old["public_id"]}))
    # The same hour is free in another semester, but not twice in one.
    ok(uni.call("owner", "post", "/school/schedules", json={**slot, "term_id": now["public_id"]}))
    assert uni.call("owner", "post", "/school/schedules", json={**slot, "term_id": now["public_id"]}).status_code == 409
    assert uni.call("owner", "post", "/school/schedules", json=slot).status_code == 409
    first = ok(uni.register("ann", "LAW 101"))
    ok(uni.call("dean", "post", f"/school/registrations/{first['public_id']}/approve"))
    assert [s["term_name"] for s in ok(uni.call("ann", "get", "/school/schedules"))] == ["Semester 1"]


def test_a_suspended_student_only_reads(uni):
    uni.admit()
    term(uni)
    first = ok(uni.register("ann", "LAW 101"))
    ok(uni.call("dean", "post", f"/school/registrations/{first['public_id']}/approve"))
    assignment = uni.assignment()
    status = f"{uni.student('ann')}/status"
    assert uni.call("dean", "post", status, json={"status": "suspended", "reason": " "}).status_code == 422
    assert uni.call("lecturer", "post", status, json={"status": "suspended", "reason": "x"}).status_code == 404
    done = ok(uni.call("dean", "post", status, json={"status": "suspended", "reason": "Exam rules"}))
    assert (done["history"][0]["to_status"], done["history"][0]["reason"], done["history"][0]["actor_name"]) == ("suspended", "Exam rules", "udean")
    assert uni.call("dean", "post", status, json={"status": "suspended", "reason": "x"}).status_code == 409
    upload = {"files": {"file": ("a.pdf", b"%PDF-1.4 x")}, "data": {"ai_used": "false"}}
    refused = uni.call("ann", "post", f"/school/assignments/{assignment}/submissions", **upload)
    assert refused.status_code == 403 and "suspended" in refused.text
    assert uni.register("ann", "LAW 102").status_code == 400
    # Old work stays readable.
    assert uni.call("ann", "get", f"/school/courses/{uni.courses['LAW 101']}/assignments").status_code == 200


def test_a_suspended_student_is_not_approved(uni):
    uni.admit()
    term(uni)
    first = ok(uni.register("ann", "LAW 101"))
    ok(uni.call("dean", "post", f"{uni.student('ann')}/status", json={"status": "deferred", "reason": "Ill"}))
    assert uni.call("dean", "post", f"/school/registrations/{first['public_id']}/approve").status_code == 409


def test_lecturers_see_only_names_and_numbers_of_their_course(uni):
    uni.admit()
    term(uni)
    first = ok(uni.register("ann", "LAW 101"))
    ok(uni.call("dean", "post", f"/school/registrations/{first['public_id']}/approve"))
    people = f"/school/courses/{uni.courses['LAW 101']}/people"
    assert ok(uni.call("lecturer", "get", people)) == [{"user_id": uni.users["ann"]["id"], "full_name": "ann", "admission_number": "LAW/001"}]
    for who in ("ann", "ben", "bizstaff", "bizdean"):
        assert uni.call(who, "get", people).status_code == 403, who
    # In a university a lecturer cannot skip the registration.
    body = {"student_id": uni.users["ben"]["id"]}
    url = f"/school/courses/{uni.courses['LAW 101']}/students"
    assert uni.call("lecturer", "post", url, json=body).status_code == 403
    ok(uni.call("new", "post", url, json=body))


def test_heads_run_courses_and_programmes_of_their_department(uni):
    body = {"name": "X", "lecturer_id": uni.users["lecturer"]["id"]}
    for unit in (None, uni.business):
        assert uni.call("dean", "post", "/school/courses", json={**body, "unit_id": unit}).status_code == 403
        assert uni.call("dean", "post", "/school/programmes", json={"name": "X", "unit_id": unit}).status_code == 403
    law = f"/school/courses/{uni.courses['LAW 101']}"
    assert uni.call("bizdean", "put", law, json={"name": "Mine"}).status_code == 403
    assert uni.call("dean", "put", law, json={"unit_id": uni.business}).status_code == 403
    assert uni.call("dean", "put", law, json={"code": "LAW 102"}).status_code == 409
    assert uni.call("lecturer", "post", "/school/terms", json={"name": "T", "starts_on": day(0), "ends_on": day(9)}).status_code == 403
    ok(uni.call("new", "post", "/school/terms", json={"name": "T", "starts_on": day(0), "ends_on": day(9)}))
    assert uni.call("dean", "delete", f"/school/programmes/{uni.llb}").status_code == 204


def test_other_schools_are_closed(client, uni):
    other = University(client, "x")
    uni.users["xowner"] = other.users["owner"]
    for path in ("/school/students", uni.student("ann"), "/school/terms", "/school/programmes", "/school/registrations"):
        assert uni.call("xowner", "get", path).status_code == 403, path


def test_a_basic_school_adds_a_whole_class(client):
    school = Team(client, "b", "school")
    ok(school.call("owner", "put", "", json={"name": "High", "school_level": "basic"}))
    for who in ("teacher", "other"):
        school.add(who, make_user(client, f"b{who}"), "employee")
    form = make_unit(school, "Form 2", kind="class")
    east = make_unit(school, "Form 2 East", form, kind="class")
    ok(place(school, east, "teacher", "head"))
    for who in ("kid1", "kid2", "kid3"):
        school.add(who, make_user(client, who), "student", unit_id=east)
    ok(school.call("teacher", "post", f"/school/students/{school.users['kid3']['id']}/status", json={"status": "withdrawn", "reason": "Moved"}))
    maths = ok(school.call("owner", "post", "/school/courses", json={"name": "Maths", "lecturer_id": school.users["other"]["id"]}))["public_id"]
    url = f"/school/courses/{maths}/classes"
    assert school.call("employee", "post", url, json={"unit_id": east}).status_code == 403
    assert ok(school.call("other", "post", url, json={"unit_id": form})) == {"added": 2, "already_there": 0}
    assert ok(school.call("teacher", "post", url, json={"unit_id": east})) == {"added": 0, "already_there": 2}
    assert [c["name"] for c in ok(school.call("kid1", "get", "/school/courses"))] == ["Maths"]
    done = ok(school.call("teacher", "patch", f"/school/students/{school.users['kid1']['id']}", json={"admission_number": "1001"}))
    assert done["is_complete"] is True
    assert ok(school.call("kid1", "get", "/school/registration"))["can_register"] is False
