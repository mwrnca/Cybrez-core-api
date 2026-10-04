"""add project completion and workspace snapshot

Revision ID: 8f3c0e7b2a91
Revises: 1411c276b4d9
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8f3c0e7b2a91"
down_revision: Union[str, Sequence[str], None] = "1411c276b4d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column(
            "is_completed",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "projects",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("completed_by_user_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("workspace_snapshot", sa.JSON(), nullable=True),
    )
    op.create_foreign_key(
        "fk_projects_completed_by_user_id_users",
        "projects",
        "users",
        ["completed_by_user_id"],
        ["public_id"],
        ondelete="SET NULL",
    )
    op.alter_column("projects", "is_completed", server_default=None)


def downgrade() -> None:
    op.drop_constraint(
        "fk_projects_completed_by_user_id_users",
        "projects",
        type_="foreignkey",
    )
    op.drop_column("projects", "workspace_snapshot")
    op.drop_column("projects", "completed_by_user_id")
    op.drop_column("projects", "completed_at")
    op.drop_column("projects", "is_completed")