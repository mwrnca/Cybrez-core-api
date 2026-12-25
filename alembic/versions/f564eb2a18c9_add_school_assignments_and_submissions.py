"""add school assignments and submissions

Revision ID: f564eb2a18c9
Revises: c13d7ab92ef4
Create Date: 2026-12-25 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f564eb2a18c9"
down_revision: Union[str, None] = "e1931c4d2a70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("allowed_file_types", sa.JSON(), nullable=False),
        sa.Column("max_file_size_bytes", sa.Integer(), nullable=False),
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
            ["organization_id"], ["organizations.public_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["course_id"], ["school_courses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.public_id"], ondelete="CASCADE"
        ),
    )
    op.create_index(
        "ix_school_assignments_public_id",
        "school_assignments",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_school_assignments_organization_id",
        "school_assignments",
        ["organization_id"],
    )
    op.create_index(
        "ix_school_assignments_course_id",
        "school_assignments",
        ["course_id"],
    )

    op.create_table(
        "school_submissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("grade", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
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
            ["assignment_id"], ["school_assignments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["users.public_id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "assignment_id",
            "student_id",
            name="uq_school_submission_assignment_student",
        ),
    )
    op.create_index(
        "ix_school_submissions_public_id",
        "school_submissions",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_school_submissions_assignment_id",
        "school_submissions",
        ["assignment_id"],
    )
    op.create_index(
        "ix_school_submissions_student_id",
        "school_submissions",
        ["student_id"],
    )

    op.create_table(
        "school_submission_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=80), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"], ["school_submissions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("storage_key"),
        sa.UniqueConstraint(
            "submission_id",
            "version_number",
            name="uq_school_submission_version_number",
        ),
    )
    op.create_index(
        "ix_school_submission_versions_public_id",
        "school_submission_versions",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_school_submission_versions_submission_id",
        "school_submission_versions",
        ["submission_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_school_submission_versions_submission_id",
        table_name="school_submission_versions",
    )
    op.drop_index(
        "ix_school_submission_versions_public_id",
        table_name="school_submission_versions",
    )
    op.drop_table("school_submission_versions")
    op.drop_index(
        "ix_school_submissions_student_id",
        table_name="school_submissions",
    )
    op.drop_index(
        "ix_school_submissions_assignment_id",
        table_name="school_submissions",
    )
    op.drop_index(
        "ix_school_submissions_public_id",
        table_name="school_submissions",
    )
    op.drop_table("school_submissions")
    op.drop_index(
        "ix_school_assignments_course_id",
        table_name="school_assignments",
    )
    op.drop_index(
        "ix_school_assignments_organization_id",
        table_name="school_assignments",
    )
    op.drop_index(
        "ix_school_assignments_public_id",
        table_name="school_assignments",
    )
    op.drop_table("school_assignments")
