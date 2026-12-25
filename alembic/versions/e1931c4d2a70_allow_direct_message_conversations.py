"""allow direct message conversations

Revision ID: e1931c4d2a70
Revises: c13d7ab92ef4
Create Date: 2026-12-25 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e1931c4d2a70"
down_revision: Union[str, None] = "c13d7ab92ef4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.alter_column(
            "service_offering_id",
            existing_type=sa.Integer(),
            nullable=True,
        )


def downgrade() -> None:
    direct_conversations_exist = op.get_bind().execute(
        sa.text(
            "SELECT 1 FROM conversations WHERE service_offering_id IS NULL LIMIT 1"
        )
    ).first()
    if direct_conversations_exist:
        raise RuntimeError(
            "Cannot downgrade while direct-message conversations exist."
        )
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.alter_column(
            "service_offering_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
