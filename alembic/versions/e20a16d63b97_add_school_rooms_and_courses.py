"""add school rooms and courses

Revision ID: e20a16d63b97
Revises: d31f0a8c6b42
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e20a16d63b97"
down_revision: Union[str, Sequence[str], None] = "d31f0a8c6b42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_rooms",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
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
    op.create_index("ix_school_rooms_id", "school_rooms", ["id"])
    op.create_index("ix_school_rooms_public_id", "school_rooms", ["public_id"])
    op.create_index("ix_school_rooms_organization_id", "school_rooms", ["organization_id"])

    op.create_table(
        "school_courses",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("lecturer_id", sa.UUID(), nullable=False),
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
            ["lecturer_id"],
            ["users.public_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    op.create_index("ix_school_courses_id", "school_courses", ["id"])
    op.create_index("ix_school_courses_public_id", "school_courses", ["public_id"])
    op.create_index("ix_school_courses_organization_id", "school_courses", ["organization_id"])
    op.create_index("ix_school_courses_lecturer_id", "school_courses", ["lecturer_id"])


def downgrade() -> None:
    op.drop_index("ix_school_courses_lecturer_id", table_name="school_courses")
    op.drop_index("ix_school_courses_organization_id", table_name="school_courses")
    op.drop_index("ix_school_courses_public_id", table_name="school_courses")
    op.drop_index("ix_school_courses_id", table_name="school_courses")
    op.drop_table("school_courses")
    op.drop_index("ix_school_rooms_organization_id", table_name="school_rooms")
    op.drop_index("ix_school_rooms_public_id", table_name="school_rooms")
    op.drop_index("ix_school_rooms_id", table_name="school_rooms")
    op.drop_table("school_rooms")
