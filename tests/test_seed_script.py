import pytest

from app.core.roles import Roles
from app.models.enums import OrganizationType, UserRole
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
    }
    accepted_account = ACCOUNT_MANIFEST[47]
    assert any(
        membership["organization_key"] == "school_nairobi"
        and membership["role"] == Roles.EMPLOYEE
        for membership in accepted_account["memberships"]
    )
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
