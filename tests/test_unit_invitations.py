"""People are invited into a department, not only into the organization."""
import pytest

from tests.helpers import API, make_user, ok
from tests.test_units import University, make_unit

pytestmark = pytest.mark.usefixtures("many_accounts")


@pytest.fixture
def uni(client):
    return University(client)


@pytest.fixture
def guest(client):
    return make_user(client, "guest")


def invite(team, by, guest, unit=None, **values):
    return team.call(
        by, "post", f"{API}/invitations/{team.id}/invite",
        json={"email": guest["email"], "role": "employee", "unit_id": unit, **values},
    )


def link_token(team, by, invitation):
    link = ok(team.call(by, "get", f"{API}/invitations/{invitation['public_id']}/link"))
    return link["acceptance_url"].rsplit("/", 1)[-1]


def accept(client, guest, token):
    return client.post(f"{API}/invitations/accept/{token}", headers=guest["headers"])


def my_units(client, team, guest):
    team.users["guest"] = guest
    return [
        (unit["name"], unit["position"], unit["job_title"])
        for unit in ok(team.call("guest", "get", "/units/me"))["units"]
    ]


def test_head_invites_and_the_person_lands_in_the_department(client, uni, guest):
    invitation = ok(invite(uni, "dean", guest, uni.public_law, job_title="Lecturer"))
    assert invitation["unit_name"] == "Public Law"
    assert invitation["invited_by_name"] == "udean"
    token = link_token(uni, "dean", invitation)

    preview = ok(client.get(f"{API}/invitations/preview/{token}"))
    assert preview["organization_name"] == "uorg"
    assert (preview["unit_name"], preview["job_title"]) == ("Public Law", "Lecturer")
    assert "email" not in preview
    assert client.get(f"{API}/invitations/preview/wrong").status_code == 404

    accepted = ok(accept(client, guest, token))
    assert accepted["placed"] is True
    assert "token" not in accepted
    assert my_units(client, uni, guest) == [("Public Law", "member", "Lecturer")]
    assert accept(client, guest, token).status_code == 400
    assert len(my_units(client, uni, guest)) == 1


def test_heads_invite_only_into_their_part_and_never_above_their_rights(uni, guest):
    assert invite(uni, "dean", guest, uni.business).status_code == 403
    assert invite(uni, "dean", guest, uni.law, role="admin").status_code == 403
    assert invite(uni, "dean", guest, uni.law, role="manager").status_code == 403
    assert invite(uni, "dean", guest).status_code == 403
    assert invite(uni, "dean", guest, uni.law, position="head").status_code == 403
    assert invite(uni, "deputy", guest, uni.public_law, position="deputy").status_code == 403
    assert invite(uni, "lecturer", guest, uni.public_law).status_code == 403
    assert invite(uni, "manager", guest, uni.law).status_code == 403
    ok(invite(uni, "dean", guest, uni.public_law, position="deputy"))
    ok(invite(uni, "deputy", guest, uni.law, role="viewer"))


def test_a_department_is_required_once_there_are_any(uni, guest):
    assert invite(uni, "owner", guest).status_code == 400
    assert invite(uni, "owner", guest, role="student").status_code == 400
    assert invite(uni, "owner", guest, uni.law, position="head").status_code == 400
    ok(invite(uni, "owner", guest, role="manager"))
    # The same rule for adding someone without an invitation.
    body = {"user_id": guest["id"], "role": "employee"}
    assert uni.call("owner", "post", "/members", json=body).status_code == 400
    head = {**body, "unit_id": uni.business, "position": "deputy"}
    assert uni.call("manager", "post", "/members", json=head).status_code == 403
    ok(uni.call("manager", "post", "/members", json={**body, "unit_id": uni.business}))


def test_heads_see_and_cancel_only_their_own_invitations(client, uni, guest):
    other = make_user(client, "other")
    mine = ok(invite(uni, "dean", guest, uni.public_law))
    theirs = ok(invite(uni, "bizdean", other, uni.business))
    listed = ok(uni.call("dean", "get", f"{API}/invitations/{uni.id}"))
    assert [i["public_id"] for i in listed] == [mine["public_id"]]
    assert uni.call("lecturer", "get", f"{API}/invitations/{uni.id}").status_code == 403
    url = f"{API}/invitations/{theirs['public_id']}"
    assert uni.call("dean", "get", f"{url}/link").status_code == 403
    assert uni.call("dean", "post", f"{url}/resend").status_code == 403
    assert uni.call("dean", "delete", url).status_code == 403
    ok(uni.call("bizdean", "delete", url))


def notified(client, uni):
    return [
        n["message"]
        for n in ok(uni.call("owner", "get", f"{API}/notifications"))
        if n["type"] == "unit_placement"
    ]


def test_deleted_department(client, uni, guest):
    unit = make_unit(uni, "Short")
    invitation = ok(invite(uni, "owner", guest, unit))
    token = link_token(uni, "owner", invitation)
    ok(uni.call("owner", "delete", f"/units/{unit}"))
    assert ok(accept(client, guest, token))["placed"] is False
    assert my_units(client, uni, guest) == []
    assert len(notified(client, uni)) == 1


def test_inviter_who_lost_the_right(client, uni, guest):
    invitation = ok(invite(uni, "bizdean", guest, uni.business))
    token = link_token(uni, "bizdean", invitation)
    path = f"/units/{uni.business}/members/{uni.users['bizdean']['id']}"
    ok(uni.call("owner", "patch", path, json={"position": "member"}))
    assert ok(accept(client, guest, token))["placed"] is False
    assert my_units(client, uni, guest) == []


def test_two_invited_heads_become_one_head_and_one_member(client, uni, guest):
    unit = make_unit(uni, "New")
    second = make_user(client, "second")
    tokens = [
        link_token(uni, "owner", ok(invite(uni, "owner", person, unit, position="head")))
        for person in (guest, second)
    ]
    assert ok(accept(client, guest, tokens[0]))["placed"] is True
    assert ok(accept(client, second, tokens[1]))["placed"] is False
    assert my_units(client, uni, guest)[0][1] == "head"
    assert my_units(client, uni, second)[0][1] == "member"


def test_old_invitations_without_a_department_still_work(client, db, uni, guest):
    from datetime import datetime, timedelta, timezone

    from app.models.invitation import Invitation

    db.add(
        Invitation(
            organization_id=uni.id, email=guest["email"], role="employee",
            token="old", expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
    )
    db.commit()
    assert ok(accept(client, guest, "old"))["placed"] is True
    assert my_units(client, uni, guest) == []


def test_who_admits_students(client, uni, guest):
    student = {"role": "student"}
    assert invite(uni, "lecturer", guest, uni.public_law, **student).status_code == 403
    assert invite(uni, "bizdean", guest, uni.law, **student).status_code == 403
    assert invite(uni, "dean", guest, uni.law, position="deputy", **student).status_code == 403
    ok(invite(uni, "publichead", guest, uni.public_law, **student))
    registry = make_unit(uni, "Registry", function="registry")
    ok(uni.call("owner", "post", f"/units/{registry}/members", json={"user_id": uni.users["new"]["id"], "position": "head"}))
    ok(invite(uni, "new", guest, uni.business, **student))
    direct = "/school/invitations/direct-message"
    body = {"email": guest["email"], "unit_id": uni.business}
    assert uni.call("lecturer", "post", direct, json=body).status_code == 403
    ok(uni.call("new", "post", direct, json=body))


def test_csv_with_departments(client, uni):
    for name in ("a", "b", "c", "d", "e"):
        make_user(client, name)
    make_unit(uni, "Office", uni.law)
    make_unit(uni, "Office", uni.business)
    csv = (
        "email,department,position,job title\n"
        "a@example.com,public law,,Lecturer\n"
        "b@example.com,Office,,\n"
        "c@example.com,Law / Office,head,Office Lead\n"
        "d@example.com,law/office,head,\n"
        "e@example.com,Nowhere,,\n"
        "guest1@example.com,Law,,\n"
    ).encode()
    files = {"file": ("m.csv", csv)}
    rows = ok(uni.call("owner", "post", "/member-import/preview", files=files))["rows"]
    assert [row["status"] for row in rows] == ["ready", "error", "ready", "error", "error", "error"]
    assert "more than one Office" in rows[1]["message"]
    assert "more than one head" in rows[3]["message"]
    assert "no department called Nowhere" in rows[4]["message"]
    assert (rows[0]["role"], rows[0]["department"]) == ("employee", "Public Law")
    assert ok(uni.call("owner", "post", "/member-import", files=files))["invited"] == 2
    invitations = ok(uni.call("owner", "get", f"{API}/invitations/{uni.id}"))
    assert {(i["unit_name"], i["position"], i["job_title"]) for i in invitations} == {
        ("Public Law", "member", "Lecturer"), ("Office", "head", "Office Lead"),
    }


def test_setup_checklist_starts_with_departments(client, uni):
    steps = {s["key"]: s["done"] for s in ok(uni.call("owner", "get", "/setup-checklist"))["steps"]}
    assert steps["departments"] is True
