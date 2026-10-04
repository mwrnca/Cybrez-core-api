"""add organization unit membership and task reviewer

Revision ID: 56a80be5977c
Revises: acb9359cc6e3
Create Date: 2026-09-30 11:41:29.965124

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "56a80be5977c"
down_revision: Union[str, Sequence[str], None] = "acb9359cc6e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organization_unit_memberships",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("organization_unit_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_unit_id"],
            ["organization_units.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.public_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_unit_id",
            "user_id",
            name="uq_organization_unit_user",
        ),
    )

    op.create_index(
        "ix_organization_unit_memberships_id",
        "organization_unit_memberships",
        ["id"],
        unique=False,
    )

    op.create_index(
        "ix_organization_unit_memberships_organization_unit_id",
        "organization_unit_memberships",
        ["organization_unit_id"],
        unique=False,
    )

    op.create_index(
        "ix_organization_unit_memberships_public_id",
        "organization_unit_memberships",
        ["public_id"],
        unique=True,
    )

    op.create_index(
        "ix_organization_unit_memberships_user_id",
        "organization_unit_memberships",
        ["user_id"],
        unique=False,
    )

    op.add_column(
        "tasks",
        sa.Column("reviewer_id", sa.Integer(), nullable=True),
    )

    op.create_index(
        "ix_tasks_reviewer_id",
        "tasks",
        ["reviewer_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_tasks_reviewer_id_users",
        "tasks",
        "users",
        ["reviewer_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_tasks_reviewer_id_users",
        "tasks",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_tasks_reviewer_id",
        table_name="tasks",
    )

    op.drop_column(
        "tasks",
        "reviewer_id",
    )

    op.drop_index(
        "ix_organization_unit_memberships_user_id",
        table_name="organization_unit_memberships",
    )

    op.drop_index(
        "ix_organization_unit_memberships_public_id",
        table_name="organization_unit_memberships",
    )

    op.drop_index(
        "ix_organization_unit_memberships_organization_unit_id",
        table_name="organization_unit_memberships",
    )

    op.drop_index(
        "ix_organization_unit_memberships_id",
        table_name="organization_unit_memberships",
    )

    op.drop_table("organization_unit_memberships")
