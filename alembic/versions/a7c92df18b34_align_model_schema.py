"""align schema constraints with models

Revision ID: a7c92df18b34
Revises: c412ed86b915
Create Date: 2026-06-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7c92df18b34"
down_revision: Union[str, Sequence[str], None] = "c412ed86b915"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE organization_units SET created_at = now() WHERE created_at IS NULL"
    )
    op.execute(
        "UPDATE organization_units SET updated_at = now() WHERE updated_at IS NULL"
    )
    op.alter_column(
        "organization_units",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    op.alter_column(
        "organization_units",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )

    op.drop_constraint(
        "organization_units_public_id_key",
        "organization_units",
        type_="unique",
    )
    op.drop_index("ix_organization_units_public_id", table_name="organization_units")
    op.create_index(
        "ix_organization_units_public_id",
        "organization_units",
        ["public_id"],
        unique=True,
    )

    for table_name in (
        "conversations",
        "direct_messages",
        "refresh_sessions",
        "service_offerings",
    ):
        op.drop_constraint(
            f"{table_name}_public_id_key",
            table_name,
            type_="unique",
        )


def downgrade() -> None:
    for table_name in (
        "service_offerings",
        "refresh_sessions",
        "direct_messages",
        "conversations",
    ):
        op.create_unique_constraint(
            f"{table_name}_public_id_key",
            table_name,
            ["public_id"],
        )

    op.drop_index("ix_organization_units_public_id", table_name="organization_units")
    op.create_index(
        "ix_organization_units_public_id",
        "organization_units",
        ["public_id"],
        unique=False,
    )
    op.create_unique_constraint(
        "organization_units_public_id_key",
        "organization_units",
        ["public_id"],
    )

    op.alter_column(
        "organization_units",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
    )
    op.alter_column(
        "organization_units",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
    )
