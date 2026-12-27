import threading

import pytest

from app.core.unit_access import UnitTree
from app.models.organization_unit_membership import OrganizationUnitMembership
from tests.helpers import Team, make_user, ok

pytestmark = pytest.mark.usefixtures("many_accounts")


def make_unit(team, name, parent=None, **values):
    return ok(
        team.call(
            "owner", "post", "/units",
            json={"name": name, "parent_unit_id": parent, **values},
        )
    )["public_id"]


def place(team, unit, who, position="member", by="owner", **values):
    return team.call(
        by, "post", f"/units/{unit}/members",
        json={"user_id": team.users[who]["id"], "position": position, **values},
    )


class University(Team):
    """Law (with Public Law under it) and Business, each with a dean."""

    def __init__(self, client, prefix="u", organization_type="school"):
        super().__init__(client, prefix, organization_type)
        for name in ("dean", "deputy", "publichead", "lecturer", "bizdean", "bizstaff"):
            self.add(name, make_user(client, prefix + name), "employee")
        # Joined before there were departments.
        self.add("new", make_user(client, f"{prefix}new"), "employee")
        self.law = make_unit(self, "Law", kind="school")
        self.public_law = make_unit(self, "Public Law", self.law)
        self.business = make_unit(self, "Business", kind="school")
        ok(place(self, self.law, "dean", "head", job_title="Dean"))
        ok(place(self, self.law, "deputy", "deputy"))
        ok(place(self, self.public_law, "publichead", "head"))
        ok(place(self, self.public_law, "lecturer"))
        ok(place(self, self.business, "bizdean", "head"))
        ok(place(self, self.business, "bizstaff"))

    def tree(self, db):
        return UnitTree(db, self.id)


def names(team, user_ids):
    ids = {str(user_id) for user_id in user_ids}
    return {key for key, user in team.users.items() if user["id"] in ids}


@pytest.fixture
def uni(client):
    return University(client)


def test_list_shows_heads_counts_and_my_rights(uni):
    units = {u["name"]: u for u in ok(uni.call("dean", "get", "/units"))}
    assert units["Law"]["head"]["full_name"] == "udean"
    assert units["Law"]["head"]["job_title"] == "Dean"
    assert [d["full_name"] for d in units["Law"]["deputies"]] == ["udeputy"]
    assert units["Law"]["member_count"] == 2
    rights = {n: (u["can_manage"], u["can_appoint"]) for n, u in units.items()}
    assert rights == {
        "Law": (True, False),
        "Public Law": (True, True),
        "Business": (False, False),
    }
    mine = ok(uni.call("dean", "get", "/units/me"))
    assert mine["organization_wide"] is False
    assert set(mine["managed_unit_ids"]) == {uni.law, uni.public_law}
    assert mine["units"][0]["is_main"] is True


def test_head_manages_people_only_in_their_own_part(client, uni):
    unplaced = ok(uni.call("dean", "get", "/units/unplaced"))
    assert "unew" in {person["user_full_name"] for person in unplaced}
    assert uni.call("lecturer", "get", "/units/unplaced").status_code == 403
    assert place(uni, uni.business, "new", by="dean").status_code == 403
    assert place(uni, uni.public_law, "bizstaff", by="dean").status_code == 403
    assert place(uni, uni.public_law, "new", by="lecturer").status_code == 403
    ok(place(uni, uni.public_law, "new", by="dean"))
    path = f"/units/{uni.public_law}/members/{uni.users['new']['id']}"
    assert uni.call("bizdean", "delete", path).status_code == 403
    ok(uni.call("publichead", "delete", path))


def test_only_people_above_choose_who_leads(client, uni):
    def change(by, unit, who, position):
        return uni.call(
            by, "patch", f"/units/{unit}/members/{uni.users[who]['id']}",
            json={"position": position},
        ).status_code

    # Below their own department a head may choose, in it they may not.
    assert change("dean", uni.public_law, "lecturer", "deputy") == 200
    assert change("dean", uni.law, "deputy", "member") == 403
    assert change("deputy", uni.public_law, "lecturer", "member") == 403
    assert change("publichead", uni.law, "dean", "member") == 403
    assert change("publichead", uni.public_law, "publichead", "member") == 403
    assert change("lecturer", uni.public_law, "lecturer", "head") == 403
    assert change("manager", uni.law, "dean", "member") == 403
    # The place is taken.
    assert change("admin", uni.law, "deputy", "head") == 400
    assert change("admin", uni.law, "dean", "member") == 200
    assert change("admin", uni.law, "deputy", "head") == 200
    # A dean cannot put themselves in charge below by accident of being added.
    assert place(uni, uni.business, "dean", "head", by="deputy").status_code == 403


def test_viewers_and_students_cannot_lead(uni):
    for who in ("viewer", "student"):
        assert place(uni, uni.business, who, "deputy").status_code == 400
    ok(place(uni, uni.business, "student"))
    ok(uni.call("owner", "patch", f"/members/{uni.users['dean']['id']}", json={"role": "viewer"}))
    units = {u["name"]: u for u in ok(uni.call("owner", "get", "/units"))}
    assert units["Law"]["head"] is None


def test_other_organizations_are_closed(client, uni):
    other = Team(client, "x")
    unit = make_unit(other, "Sales")
    dean = uni.users["dean"]
    other.users["dean"] = dean
    assert other.call("dean", "get", "/units").status_code == 403
    assert other.call("dean", "get", "/units/me").status_code == 403
    # A department of another organization, reached through your own.
    assert uni.call("owner", "delete", f"/units/{unit}").status_code == 404
    assert place(uni, unit, "dean").status_code == 404
    assert uni.call("owner", "put", f"/units/{uni.law}", json={"parent_unit_id": unit}).status_code == 404


def test_moving_a_department_moves_the_rights(uni):
    path = f"/units/{uni.public_law}"
    assert uni.call("owner", "put", f"/units/{uni.law}", json={"parent_unit_id": uni.public_law}).status_code == 400
    assert uni.call("dean", "put", path, json={"parent_unit_id": uni.business}).status_code == 403
    ok(uni.call("owner", "put", path, json={"parent_unit_id": uni.business}))
    assert ok(uni.call("dean", "get", "/units/me"))["managed_unit_ids"] == [uni.law]
    assert uni.public_law in ok(uni.call("bizdean", "get", "/units/me"))["managed_unit_ids"]


def test_who_approves_work(uni, db):
    tree = uni.tree(db)
    ids = {key: user["id"] for key, user in uni.users.items()}
    from uuid import UUID

    law, public_law = (
        next(i for i, leaders in tree.leaders.items() if UUID(ids[head]) in leaders)
        for head in ("dean", "publichead")
    )

    def approvers(unit, who):
        return names(uni, tree.approvers(unit, UUID(ids[who])))

    def allowed(unit, who):
        return {
            key for key, value in ids.items()
            if tree.can_approve(UUID(value), unit, UUID(ids[who]))
        }

    assert approvers(public_law, "lecturer") == {"publichead"}
    assert allowed(public_law, "lecturer") == {
        "publichead", "dean", "deputy", "owner", "admin", "manager",
    }
    # Nobody approves themselves, or the person who leads them.
    assert approvers(public_law, "publichead") == {"dean", "deputy"}
    assert approvers(law, "deputy") == {"dean"}
    assert approvers(law, "dean") == {"owner", "admin"}
    assert "publichead" not in allowed(public_law, "dean")
    assert "deputy" not in allowed(law, "dean")
    assert approvers(law, "manager") == {"owner", "admin"}
    assert allowed(None, "owner") == {"admin"}


def test_without_a_head_approval_goes_up(uni, db):
    from uuid import UUID

    unit = f"/units/{uni.public_law}/members/{uni.users['publichead']['id']}"
    ok(uni.call("owner", "patch", unit, json={"position": "member"}))
    placed = db.query(OrganizationUnitMembership).filter_by(user_id=UUID(uni.users["lecturer"]["id"])).one()
    tree = uni.tree(db)
    person = UUID(uni.users["lecturer"]["id"])
    assert names(uni, tree.approvers(placed.organization_unit_id, person)) == {"dean", "deputy"}


def test_a_used_department_cannot_be_deleted(uni):
    response = uni.call("owner", "delete", f"/units/{uni.law}")
    assert response.status_code == 409
    assert "2 people" in response.json()["detail"]
    assert "1 department under it" in response.json()["detail"]
    empty = make_unit(uni, "Empty")
    assert uni.call("dean", "delete", f"/units/{empty}").status_code == 403
    ok(uni.call("owner", "delete", f"/units/{empty}"))


def test_main_department(uni):
    ok(place(uni, uni.law, "lecturer"))
    path = f"/units/{uni.law}/members/{uni.users['lecturer']['id']}"
    assert uni.call("publichead", "patch", path, json={"is_main": True}).status_code == 403
    assert ok(uni.call("dean", "patch", path, json={"is_main": True}))["is_main"]

    def mine():
        return {u["name"]: u["is_main"] for u in ok(uni.call("lecturer", "get", "/units/me"))["units"]}

    assert mine() == {"Law": True, "Public Law": False}
    ok(uni.call("dean", "delete", path))
    assert mine() == {"Public Law": True}


def test_leaving_the_organization_ends_the_position(uni):
    ok(uni.call("owner", "delete", f"/members/{uni.users['dean']['id']}"))
    units = {u["name"]: u for u in ok(uni.call("owner", "get", "/units"))}
    assert units["Law"]["head"] is None
    # Coming back does not bring the old position back.
    uni.add("dean", uni.users["dean"], "employee", unit_id=uni.law)
    assert ok(uni.call("dean", "get", "/units/me"))["units"][0]["position"] == "member"


def test_set_up_a_whole_structure_once(client):
    team = Team(client, "s", "school")
    body = {
        "school_level": "higher",
        "units": [
            {"name": "School of Law", "kind": "school", "children": [{"name": "Public Law"}]},
            {"name": "Registry", "function": "registry"},
        ],
    }
    assert team.call("manager", "post", "/units/setup", json=body).status_code == 403
    units = {u["name"]: u for u in ok(team.call("owner", "post", "/units/setup", json=body))}
    assert units["Public Law"]["parent_unit_id"] == units["School of Law"]["public_id"]
    assert units["Registry"]["function"] == "registry"
    assert ok(team.call("owner", "get"))["school_level"] == "higher"
    assert team.call("owner", "post", "/units/setup", json=body).status_code == 400
    deep = {"name": "1", "children": [{"name": "2", "children": [{"name": "3", "children": [{"name": "4", "children": [{"name": "5", "children": [{"name": "6", "children": [{"name": "7"}]}]}]}]}]}]}
    empty = Team(client, "d")
    assert empty.call("owner", "post", "/units/setup", json={"units": [deep]}).status_code == 400
    assert ok(empty.call("owner", "get", "/units")) == []


def test_two_heads_at_the_same_moment(client, db, uni):
    """Two separate connections, as in real life. Only one may win."""
    from uuid import UUID

    from app.models.organization_unit import OrganizationUnit
    from app.services.organization_unit_membership_service import (
        OrganizationUnitMembershipService,
    )
    from tests.conftest import TestingSessionLocal, engine

    if engine.dialect.name != "postgresql":
        pytest.skip("needs PostgreSQL")
    unit = make_unit(uni, "New")
    db.commit()
    start, results = threading.Barrier(2), []

    def appoint(who):
        with TestingSessionLocal() as session:
            found = session.query(OrganizationUnit).filter_by(public_id=UUID(unit)).one()
            start.wait()
            try:
                OrganizationUnitMembershipService.place(
                    session, found, UUID(uni.users[who]["id"]), "head"
                )
                session.commit()
                results.append("ok")
            except ValueError:
                results.append("refused")

    threads = [threading.Thread(target=appoint, args=(w,)) for w in ("lecturer", "bizstaff")]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert sorted(results) == ["ok", "refused"]
