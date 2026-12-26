"""add school ai policy, declarations and optional ai check

Revision ID: b3d7f1c92e58
Revises: 9e6d2c4abf11
Create Date: 2026-12-27 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b3d7f1c92e58"
down_revision: Union[str, None] = "9e6d2c4abf11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_ai_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approved_tools", sa.JSON(), nullable=False),
        sa.Column("ai_writing_check_enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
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
            ["updated_by"], ["users.public_id"], ondelete="SET NULL"
        ),
    )
    op.create_index(
        "ix_school_ai_policies_id", "school_ai_policies", ["id"]
    )
    op.create_index(
        "ix_school_ai_policies_organization_id",
        "school_ai_policies",
        ["organization_id"],
        unique=True,
    )
    op.add_column(
        "school_courses",
        sa.Column(
            "ai_policy",
            sa.String(length=32),
            server_default="not_set",
            nullable=False,
        ),
    )
    op.add_column(
        "school_courses", sa.Column("ai_policy_note", sa.Text(), nullable=True)
    )
    for column in (
        sa.Column("ai_used", sa.Boolean(), nullable=True),
        sa.Column("ai_tools_used", sa.JSON(), nullable=True),
        sa.Column("ai_usage_note", sa.Text(), nullable=True),
        sa.Column("ai_policy_at_submission", sa.String(length=32), nullable=True),
    ):
        op.add_column("school_submission_versions", column)
    for column in (
        sa.Column("ai_check_score_percent", sa.Numeric(5, 2), nullable=True),
        sa.Column("ai_check_provider", sa.String(length=255), nullable=True),
        sa.Column("ai_checked_at", sa.DateTime(timezone=True), nullable=True),
    ):
        op.add_column("school_integrity_reports", column)


def downgrade() -> None:
    for name in ("ai_checked_at", "ai_check_provider", "ai_check_score_percent"):
        op.drop_column("school_integrity_reports", name)
    for name in (
        "ai_policy_at_submission",
        "ai_usage_note",
        "ai_tools_used",
        "ai_used",
    ):
        op.drop_column("school_submission_versions", name)
    op.drop_column("school_courses", "ai_policy_note")
    op.drop_column("school_courses", "ai_policy")
    op.drop_table("school_ai_policies")
