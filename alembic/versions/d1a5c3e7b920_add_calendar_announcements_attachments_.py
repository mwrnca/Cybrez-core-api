"""add calendar announcements attachments and member chats

Revision ID: d1a5c3e7b920
Revises: c8e4a6d2f017
Create Date: 2026-12-27 11:39:44.226988

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd1a5c3e7b920'
down_revision: Union[str, Sequence[str], None] = 'c8e4a6d2f017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('announcements',
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_announcements_organization_id'), 'announcements', ['organization_id'], unique=False)
    op.create_index(op.f('ix_announcements_public_id'), 'announcements', ['public_id'], unique=True)
    op.create_table('organization_events',
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('place', sa.String(length=255), nullable=True),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('ends_at IS NULL OR ends_at > starts_at', name='ck_organization_events_time_range'),
    sa.ForeignKeyConstraint(['created_by'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_organization_events_organization_id'), 'organization_events', ['organization_id'], unique=False)
    op.create_index(op.f('ix_organization_events_public_id'), 'organization_events', ['public_id'], unique=True)
    op.create_index(op.f('ix_organization_events_starts_at'), 'organization_events', ['starts_at'], unique=False)
    op.create_table('setup_checklist_dismissals',
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('dismissed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.create_table('task_attachments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('uploaded_by', sa.UUID(), nullable=True),
    sa.Column('storage_key', sa.String(length=80), nullable=False),
    sa.Column('original_filename', sa.String(length=255), nullable=False),
    sa.Column('file_size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.public_id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('storage_key')
    )
    op.create_index(op.f('ix_task_attachments_public_id'), 'task_attachments', ['public_id'], unique=True)
    op.create_index(op.f('ix_task_attachments_task_id'), 'task_attachments', ['task_id'], unique=False)
    op.add_column('conversations', sa.Column('organization_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_conversations_organization_id'), 'conversations', ['organization_id'], unique=False)
    op.create_foreign_key('conversations_organization_id_fkey', 'conversations', 'organizations', ['organization_id'], ['public_id'], ondelete='CASCADE')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('conversations_organization_id_fkey', 'conversations', type_='foreignkey')
    op.drop_index(op.f('ix_conversations_organization_id'), table_name='conversations')
    op.drop_column('conversations', 'organization_id')
    op.drop_index(op.f('ix_task_attachments_task_id'), table_name='task_attachments')
    op.drop_index(op.f('ix_task_attachments_public_id'), table_name='task_attachments')
    op.drop_table('task_attachments')
    op.drop_table('setup_checklist_dismissals')
    op.drop_index(op.f('ix_organization_events_starts_at'), table_name='organization_events')
    op.drop_index(op.f('ix_organization_events_public_id'), table_name='organization_events')
    op.drop_index(op.f('ix_organization_events_organization_id'), table_name='organization_events')
    op.drop_table('organization_events')
    op.drop_index(op.f('ix_announcements_public_id'), table_name='announcements')
    op.drop_index(op.f('ix_announcements_organization_id'), table_name='announcements')
    op.drop_table('announcements')
