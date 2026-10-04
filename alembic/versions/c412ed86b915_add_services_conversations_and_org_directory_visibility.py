"""add services, conversations and organization directory visibility

Revision ID: c412ed86b915
Revises: 8f3c0e7b2a91
Create Date: 2026-10-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c412ed86b915"
down_revision: Union[str, Sequence[str], None] = "8f3c0e7b2a91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("is_directory_visible", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.alter_column("organizations", "is_directory_visible", server_default=None)

    op.create_table(
        "service_offerings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("persona_id", sa.Integer(), nullable=False),
        sa.Column("provider_user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=400), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("rate_description", sa.String(length=160), nullable=True),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["persona_id"], ["personas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provider_user_id"], ["users.public_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["deleted_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    op.create_index("ix_service_offerings_id", "service_offerings", ["id"])
    op.create_index("ix_service_offerings_public_id", "service_offerings", ["public_id"], unique=True)
    op.create_index("ix_service_offerings_persona_id", "service_offerings", ["persona_id"])
    op.create_index("ix_service_offerings_provider_user_id", "service_offerings", ["provider_user_id"])

    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("service_offering_id", sa.Integer(), nullable=False),
        sa.Column("requester_user_id", sa.UUID(), nullable=False),
        sa.Column("provider_user_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["service_offering_id"], ["service_offerings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requester_user_id"], ["users.public_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provider_user_id"], ["users.public_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
        sa.UniqueConstraint("service_offering_id", "requester_user_id", name="uq_conversation_offer_requester"),
    )
    op.create_index("ix_conversations_id", "conversations", ["id"])
    op.create_index("ix_conversations_public_id", "conversations", ["public_id"], unique=True)
    op.create_index("ix_conversations_service_offering_id", "conversations", ["service_offering_id"])

    op.create_table(
        "direct_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("sender_user_id", sa.UUID(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sender_user_id"], ["users.public_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    op.create_index("ix_direct_messages_id", "direct_messages", ["id"])
    op.create_index("ix_direct_messages_public_id", "direct_messages", ["public_id"], unique=True)
    op.create_index("ix_direct_messages_conversation_id", "direct_messages", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_direct_messages_conversation_id", table_name="direct_messages")
    op.drop_index("ix_direct_messages_public_id", table_name="direct_messages")
    op.drop_index("ix_direct_messages_id", table_name="direct_messages")
    op.drop_table("direct_messages")

    op.drop_index("ix_conversations_service_offering_id", table_name="conversations")
    op.drop_index("ix_conversations_public_id", table_name="conversations")
    op.drop_index("ix_conversations_id", table_name="conversations")
    op.drop_table("conversations")

    op.drop_index("ix_service_offerings_provider_user_id", table_name="service_offerings")
    op.drop_index("ix_service_offerings_persona_id", table_name="service_offerings")
    op.drop_index("ix_service_offerings_public_id", table_name="service_offerings")
    op.drop_index("ix_service_offerings_id", table_name="service_offerings")
    op.drop_table("service_offerings")

    op.drop_column("organizations", "is_directory_visible")