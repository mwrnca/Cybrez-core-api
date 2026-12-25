"""merge school assignment and notification branches

Revision ID: d4ac892f1b36
Revises: a8d52c9014fe, f564eb2a18c9
Create Date: 2026-12-25 17:05:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "d4ac892f1b36"
down_revision: Union[str, Sequence[str], None] = (
    "a8d52c9014fe",
    "f564eb2a18c9",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
