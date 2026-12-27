"""add positions, job titles and main departments

Revision ID: a1d4c7e2f905
Revises: f3c7e5a9db42
Create Date: 2026-12-28 09:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1d4c7e2f905"
down_revision: Union[str, Sequence[str], None] = "f3c7e5a9db42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UNITS = "organization_units"
PEOPLE = "organization_unit_memberships"


def upgrade() -> None:
    op.add_column("organizations", sa.Column("school_level", sa.String(20), nullable=True))
    op.add_column(
        UNITS,
        sa.Column("kind", sa.String(20), nullable=False, server_default="department"),
    )
    op.add_column(UNITS, sa.Column("function", sa.String(40), nullable=True))

    op.add_column(PEOPLE, sa.Column("organization_id", sa.UUID(), nullable=True))
    op.add_column(
        PEOPLE,
        sa.Column("position", sa.String(20), nullable=False, server_default="member"),
    )
    op.add_column(PEOPLE, sa.Column("job_title", sa.String(120), nullable=True))
    op.add_column(
        PEOPLE,
        sa.Column("is_main", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # People who left an organization used to stay in its departments.
    op.execute(
        """
        DELETE FROM organization_unit_memberships AS placed
        USING organization_units AS unit
        WHERE unit.id = placed.organization_unit_id
          AND NOT EXISTS (
              SELECT 1 FROM memberships
              WHERE memberships.organization_id = unit.organization_id
                AND memberships.user_id = placed.user_id
          )
        """
    )
    op.execute(
        """
        UPDATE organization_unit_memberships AS placed
        SET organization_id = unit.organization_id
        FROM organization_units AS unit
        WHERE unit.id = placed.organization_unit_id
        """
    )
    # The first department someone was put in becomes their main one.
    op.execute(
        """
        UPDATE organization_unit_memberships
        SET is_main = true
        WHERE id IN (
            SELECT MIN(id) FROM organization_unit_memberships
            GROUP BY organization_id, user_id
        )
        """
    )
    op.alter_column(PEOPLE, "organization_id", nullable=False)
    op.create_foreign_key(
        "fk_organization_unit_memberships_organization_id",
        PEOPLE, "organizations", ["organization_id"], ["public_id"], ondelete="CASCADE",
    )
    op.create_index(op.f("ix_organization_unit_memberships_organization_id"), PEOPLE, ["organization_id"])
    op.create_check_constraint(
        "ck_organization_unit_memberships_position",
        PEOPLE, "position IN ('head', 'deputy', 'member')",
    )
    op.create_index(
        "uq_organization_unit_head", PEOPLE, ["organization_unit_id"],
        unique=True, postgresql_where=sa.text("position = 'head'"),
    )
    op.create_index(
        "uq_organization_unit_main", PEOPLE, ["organization_id", "user_id"],
        unique=True, postgresql_where=sa.text("is_main"),
    )


def downgrade() -> None:
    op.drop_index("uq_organization_unit_main", table_name=PEOPLE)
    op.drop_index("uq_organization_unit_head", table_name=PEOPLE)
    op.drop_constraint("ck_organization_unit_memberships_position", PEOPLE, type_="check")
    op.drop_index(op.f("ix_organization_unit_memberships_organization_id"), table_name=PEOPLE)
    op.drop_constraint(
        "fk_organization_unit_memberships_organization_id", PEOPLE, type_="foreignkey"
    )
    for column in ("is_main", "job_title", "position", "organization_id"):
        op.drop_column(PEOPLE, column)
    op.drop_column(UNITS, "function")
    op.drop_column(UNITS, "kind")
    op.drop_column("organizations", "school_level")
