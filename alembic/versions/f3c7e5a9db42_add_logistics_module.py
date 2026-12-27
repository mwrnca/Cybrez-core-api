"""add logistics module

Revision ID: f3c7e5a9db42
Revises: e2b6d4f8ca31
Create Date: 2026-12-27 12:01:35.066195

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3c7e5a9db42'
down_revision: Union[str, Sequence[str], None] = 'e2b6d4f8ca31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('logistics_drivers',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'user_id', name='uq_logistics_drivers_user')
    )
    op.create_index(op.f('ix_logistics_drivers_organization_id'), 'logistics_drivers', ['organization_id'], unique=False)
    op.create_index(op.f('ix_logistics_drivers_public_id'), 'logistics_drivers', ['public_id'], unique=True)
    op.create_index(op.f('ix_logistics_drivers_user_id'), 'logistics_drivers', ['user_id'], unique=False)
    op.create_table('logistics_vehicles',
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('plate', sa.String(length=20), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'plate', name='uq_logistics_vehicles_plate')
    )
    op.create_index(op.f('ix_logistics_vehicles_organization_id'), 'logistics_vehicles', ['organization_id'], unique=False)
    op.create_index(op.f('ix_logistics_vehicles_public_id'), 'logistics_vehicles', ['public_id'], unique=True)
    op.create_table('deliveries',
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('pickup_address', sa.String(length=255), nullable=False),
    sa.Column('dropoff_address', sa.String(length=255), nullable=False),
    sa.Column('recipient_name', sa.String(length=160), nullable=False),
    sa.Column('recipient_phone', sa.String(length=40), nullable=True),
    sa.Column('route_notes', sa.Text(), nullable=True),
    sa.Column('scheduled_start', sa.DateTime(timezone=True), nullable=False),
    sa.Column('scheduled_end', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
    sa.Column('driver_id', sa.UUID(), nullable=True),
    sa.Column('vehicle_id', sa.Integer(), nullable=True),
    sa.Column('failure_reason', sa.String(length=500), nullable=True),
    sa.Column('received_by', sa.String(length=160), nullable=True),
    sa.Column('proof_storage_key', sa.String(length=80), nullable=True),
    sa.Column('picked_up_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'assigned', 'picked_up', 'in_transit', 'delivered', 'failed')", name='ck_deliveries_status'),
    sa.CheckConstraint('scheduled_end > scheduled_start', name='ck_deliveries_times'),
    sa.ForeignKeyConstraint(['created_by'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['driver_id'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vehicle_id'], ['logistics_vehicles.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('proof_storage_key')
    )
    op.create_index(op.f('ix_deliveries_driver_id'), 'deliveries', ['driver_id'], unique=False)
    op.create_index(op.f('ix_deliveries_organization_id'), 'deliveries', ['organization_id'], unique=False)
    op.create_index(op.f('ix_deliveries_public_id'), 'deliveries', ['public_id'], unique=True)
    op.create_index(op.f('ix_deliveries_scheduled_start'), 'deliveries', ['scheduled_start'], unique=False)
    op.create_index(op.f('ix_deliveries_vehicle_id'), 'deliveries', ['vehicle_id'], unique=False)
    op.create_table('delivery_notes',
    sa.Column('delivery_id', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['delivery_id'], ['deliveries.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_delivery_notes_delivery_id'), 'delivery_notes', ['delivery_id'], unique=False)
    op.create_index(op.f('ix_delivery_notes_organization_id'), 'delivery_notes', ['organization_id'], unique=False)
    op.create_index(op.f('ix_delivery_notes_public_id'), 'delivery_notes', ['public_id'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_delivery_notes_public_id'), table_name='delivery_notes')
    op.drop_index(op.f('ix_delivery_notes_organization_id'), table_name='delivery_notes')
    op.drop_index(op.f('ix_delivery_notes_delivery_id'), table_name='delivery_notes')
    op.drop_table('delivery_notes')
    op.drop_index(op.f('ix_deliveries_vehicle_id'), table_name='deliveries')
    op.drop_index(op.f('ix_deliveries_scheduled_start'), table_name='deliveries')
    op.drop_index(op.f('ix_deliveries_public_id'), table_name='deliveries')
    op.drop_index(op.f('ix_deliveries_organization_id'), table_name='deliveries')
    op.drop_index(op.f('ix_deliveries_driver_id'), table_name='deliveries')
    op.drop_table('deliveries')
    op.drop_index(op.f('ix_logistics_vehicles_public_id'), table_name='logistics_vehicles')
    op.drop_index(op.f('ix_logistics_vehicles_organization_id'), table_name='logistics_vehicles')
    op.drop_table('logistics_vehicles')
    op.drop_index(op.f('ix_logistics_drivers_user_id'), table_name='logistics_drivers')
    op.drop_index(op.f('ix_logistics_drivers_public_id'), table_name='logistics_drivers')
    op.drop_index(op.f('ix_logistics_drivers_organization_id'), table_name='logistics_drivers')
    op.drop_table('logistics_drivers')
