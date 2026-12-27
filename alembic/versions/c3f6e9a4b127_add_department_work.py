"""tasks and projects of a department, and who approves

Revision ID: c3f6e9a4b127
Revises: b2e5d8f3a016
Create Date: 2026-12-28 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3f6e9a4b127"
down_revision: Union[str, Sequence[str], None] = "b2e5d8f3a016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("created_by_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_tasks_created_by_id"), "tasks", ["created_by_id"])
    op.create_foreign_key(
        "fk_tasks_created_by_id", "tasks", "users",
        ["created_by_id"], ["id"], ondelete="SET NULL",
    )
    op.add_column(
        "tasks",
        sa.Column("needs_approval", sa.Boolean(), nullable=False, server_default="false"),
    )
    # Someone was chosen to check these tasks, so they need approval.
    op.execute("UPDATE tasks SET needs_approval = true WHERE reviewer_id IS NOT NULL")
    op.add_column("projects", sa.Column("organization_unit_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_projects_organization_unit_id"), "projects", ["organization_unit_id"])
    op.create_foreign_key(
        "fk_projects_organization_unit_id", "projects", "organization_units",
        ["organization_unit_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_projects_organization_unit_id", "projects", type_="foreignkey")
    op.drop_index(op.f("ix_projects_organization_unit_id"), table_name="projects")
    op.drop_column("projects", "organization_unit_id")
    op.drop_column("tasks", "needs_approval")
    op.drop_constraint("fk_tasks_created_by_id", "tasks", type_="foreignkey")
    op.drop_index(op.f("ix_tasks_created_by_id"), table_name="tasks")
    op.drop_column("tasks", "created_by_id")
