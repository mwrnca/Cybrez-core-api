"""add task result review fields

Revision ID: 1411c276b4d9
Revises: 56a80be5977c
Create Date: 2026-09-30 12:33:08.333116

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "1411c276b4d9"
down_revision: Union[str, Sequence[str], None] = "56a80be5977c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tasks",
        sa.Column("result", sa.Text(), nullable=True),
    )
    op.add_column(
        "tasks",
        sa.Column("reviewer_feedback", sa.Text(), nullable=True),
    )
    op.add_column(
        "tasks",
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "tasks",
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("tasks", "reviewed_at")
    op.drop_column("tasks", "submitted_at")
    op.drop_column("tasks", "reviewer_feedback")
    op.drop_column("tasks", "result")