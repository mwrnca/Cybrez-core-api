"""add school events

Revision ID: a914dc670b25
Revises: f70c1a8b2d64
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a914dc670b25"
down_revision: Union[str, Sequence[str], None] = "f70c1a8b2d64"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_time", sa.Time(), nullable=False),
        sa.Column("place", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.public_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    op.create_index("ix_school_events_id", "school_events", ["id"])
    op.create_index("ix_school_events_public_id", "school_events", ["public_id"])
    op.create_index("ix_school_events_organization_id", "school_events", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_school_events_organization_id", table_name="school_events")
    op.drop_index("ix_school_events_public_id", table_name="school_events")
    op.drop_index("ix_school_events_id", table_name="school_events")
    op.drop_table("school_events")
