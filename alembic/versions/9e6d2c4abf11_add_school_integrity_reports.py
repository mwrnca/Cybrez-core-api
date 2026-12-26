"""add school integrity reports

Revision ID: 9e6d2c4abf11
Revises: d4ac892f1b36
Create Date: 2026-12-25 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "9e6d2c4abf11"
down_revision: Union[str, None] = "d4ac892f1b36"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_integrity_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("submission_version_id", sa.Integer(), nullable=False),
        sa.Column("similarity_percent", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("matching_scope", sa.String(length=40), nullable=True),
        sa.Column("matching_passages", sa.JSON(), nullable=False),
        sa.Column("analysis_status", sa.String(length=24), nullable=False),
        sa.Column("analysis_note", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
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
            ["assignment_id"],
            ["school_assignments.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["school_submissions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submission_version_id"],
            ["school_submission_versions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.public_id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "submission_version_id",
            name="uq_school_integrity_report_submission_version",
        ),
    )
    op.create_index(
        "ix_school_integrity_reports_public_id",
        "school_integrity_reports",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_school_integrity_reports_organization_id",
        "school_integrity_reports",
        ["organization_id"],
    )
    op.create_index(
        "ix_school_integrity_reports_assignment_id",
        "school_integrity_reports",
        ["assignment_id"],
    )
    op.create_index(
        "ix_school_integrity_reports_submission_id",
        "school_integrity_reports",
        ["submission_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_school_integrity_reports_submission_id",
        table_name="school_integrity_reports",
    )
    op.drop_index(
        "ix_school_integrity_reports_assignment_id",
        table_name="school_integrity_reports",
    )
    op.drop_index(
        "ix_school_integrity_reports_organization_id",
        table_name="school_integrity_reports",
    )
    op.drop_index(
        "ix_school_integrity_reports_public_id",
        table_name="school_integrity_reports",
    )
    op.drop_table("school_integrity_reports")
