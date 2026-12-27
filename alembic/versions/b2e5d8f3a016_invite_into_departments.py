"""invite people into a department

Revision ID: b2e5d8f3a016
Revises: a1d4c7e2f905
Create Date: 2026-12-28 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2e5d8f3a016"
down_revision: Union[str, Sequence[str], None] = "a1d4c7e2f905"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("invitations", sa.Column("organization_unit_id", sa.Integer(), nullable=True))
    op.add_column(
        "invitations",
        sa.Column("position", sa.String(20), nullable=False, server_default="member"),
    )
    op.add_column("invitations", sa.Column("job_title", sa.String(120), nullable=True))
    op.add_column("invitations", sa.Column("invited_by_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_invitations_organization_unit_id"), "invitations", ["organization_unit_id"])
    op.create_foreign_key(
        "fk_invitations_organization_unit_id", "invitations", "organization_units",
        ["organization_unit_id"], ["id"], ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_invitations_invited_by_id", "invitations", "users",
        ["invited_by_id"], ["public_id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_invitations_invited_by_id", "invitations", type_="foreignkey")
    op.drop_constraint("fk_invitations_organization_unit_id", "invitations", type_="foreignkey")
    op.drop_index(op.f("ix_invitations_organization_unit_id"), table_name="invitations")
    for column in ("invited_by_id", "job_title", "position", "organization_unit_id"):
        op.drop_column("invitations", column)
