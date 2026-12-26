"""match school indexes to models

Several school tables had a non-unique index plus a separate unique constraint
on public_id, where the models describe one unique index. Some id indexes were
also missing. No data is changed.

Revision ID: c8e4a6d2f017
Revises: b3d7f1c92e58
Create Date: 2026-12-27 02:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "c8e4a6d2f017"
down_revision: Union[str, None] = "b3d7f1c92e58"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PUBLIC_ID_TABLES = (
    "school_courses",
    "school_events",
    "school_rooms",
    "school_schedules",
)
ID_INDEX_TABLES = (
    "school_assignments",
    "school_course_enrollments",
    "school_integrity_reports",
    "school_submission_versions",
    "school_submissions",
)


def upgrade() -> None:
    for table in PUBLIC_ID_TABLES:
        op.drop_index(f"ix_{table}_public_id", table_name=table)
        op.create_index(f"ix_{table}_public_id", table, ["public_id"], unique=True)
        op.drop_constraint(f"{table}_public_id_key", table, type_="unique")
    # This table already has a unique index as well as the constraint.
    op.drop_constraint(
        "school_course_enrollments_public_id_key",
        "school_course_enrollments",
        type_="unique",
    )
    for table in ID_INDEX_TABLES:
        op.create_index(f"ix_{table}_id", table, ["id"])


def downgrade() -> None:
    for table in ID_INDEX_TABLES:
        op.drop_index(f"ix_{table}_id", table_name=table)
    op.create_unique_constraint(
        "school_course_enrollments_public_id_key",
        "school_course_enrollments",
        ["public_id"],
    )
    for table in PUBLIC_ID_TABLES:
        op.create_unique_constraint(f"{table}_public_id_key", table, ["public_id"])
        op.drop_index(f"ix_{table}_public_id", table_name=table)
        op.create_index(f"ix_{table}_public_id", table, ["public_id"])
