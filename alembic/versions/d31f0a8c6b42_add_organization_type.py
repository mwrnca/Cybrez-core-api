"""add organization type

Revision ID: d31f0a8c6b42
Revises: cb02a172084a
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d31f0a8c6b42"
down_revision: Union[str, Sequence[str], None] = "a7c92df18b34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "organization_type",
            sa.String(length=30),
            server_default="general",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_organizations_organization_type",
        "organizations",
        "organization_type IN ('general', 'school', 'hotel', 'logistics')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_organizations_organization_type",
        "organizations",
        type_="check",
    )
    op.drop_column("organizations", "organization_type")
