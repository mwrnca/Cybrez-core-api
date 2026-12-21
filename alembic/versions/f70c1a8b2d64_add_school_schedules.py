"""add school schedules

Revision ID: f70c1a8b2d64
Revises: e20a16d63b97
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f70c1a8b2d64"
down_revision: Union[str, Sequence[str], None] = "e20a16d63b97"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_schedules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["school_courses.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["school_rooms.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "weekday >= 0 AND weekday <= 6",
            name="ck_school_schedules_weekday",
        ),
        sa.CheckConstraint(
            "start_time < end_time",
            name="ck_school_schedules_time_range",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    op.create_index("ix_school_schedules_id", "school_schedules", ["id"])
    op.create_index("ix_school_schedules_public_id", "school_schedules", ["public_id"])
    op.create_index("ix_school_schedules_organization_id", "school_schedules", ["organization_id"])
    op.create_index("ix_school_schedules_course_id", "school_schedules", ["course_id"])
    op.create_index("ix_school_schedules_room_id", "school_schedules", ["room_id"])


def downgrade() -> None:
    op.drop_index("ix_school_schedules_room_id", table_name="school_schedules")
    op.drop_index("ix_school_schedules_course_id", table_name="school_schedules")
    op.drop_index("ix_school_schedules_organization_id", table_name="school_schedules")
    op.drop_index("ix_school_schedules_public_id", table_name="school_schedules")
    op.drop_index("ix_school_schedules_id", table_name="school_schedules")
    op.drop_table("school_schedules")
