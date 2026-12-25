"""add school course enrollments

Revision ID: c13d7ab92ef4
Revises: b7e91f3a2c6d
Create Date: 2026-12-25 15:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c13d7ab92ef4"
down_revision: Union[str, None] = "b7e91f3a2c6d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_course_enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["course_id"], ["school_courses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["users.public_id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("public_id"),
        sa.UniqueConstraint(
            "course_id", "student_id", name="uq_school_course_enrollment"
        ),
    )
    op.create_index(
        "ix_school_course_enrollments_public_id",
        "school_course_enrollments",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_school_course_enrollments_course_id",
        "school_course_enrollments",
        ["course_id"],
    )
    op.create_index(
        "ix_school_course_enrollments_student_id",
        "school_course_enrollments",
        ["student_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_school_course_enrollments_student_id",
        table_name="school_course_enrollments",
    )
    op.drop_index(
        "ix_school_course_enrollments_course_id",
        table_name="school_course_enrollments",
    )
    op.drop_index(
        "ix_school_course_enrollments_public_id",
        table_name="school_course_enrollments",
    )
    op.drop_table("school_course_enrollments")
