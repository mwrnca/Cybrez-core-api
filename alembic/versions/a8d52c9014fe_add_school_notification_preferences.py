"""add school notification preferences and delivery errors

Revision ID: a8d52c9014fe
Revises: b7e91f3a2c6d
Create Date: 2026-12-25 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8d52c9014fe"
down_revision: Union[str, None] = "b7e91f3a2c6d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for column_name in (
        "school_assignments",
        "assignment_due_reminders",
        "submission_receipts",
        "submission_feedback",
    ):
        op.add_column(
            "notification_preferences",
            sa.Column(
                column_name,
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        )
    op.add_column(
        "notification_delivery_logs",
        sa.Column("error_message", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notification_delivery_logs", "error_message")
    for column_name in (
        "submission_feedback",
        "submission_receipts",
        "assignment_due_reminders",
        "school_assignments",
    ):
        op.drop_column("notification_preferences", column_name)
