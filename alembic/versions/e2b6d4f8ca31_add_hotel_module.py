"""add hotel module

Revision ID: e2b6d4f8ca31
Revises: d1a5c3e7b920
Create Date: 2026-12-27 11:51:47.229373

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e2b6d4f8ca31'
down_revision: Union[str, Sequence[str], None] = 'd1a5c3e7b920'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('hotel_room_types',
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('capacity', sa.Integer(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('capacity > 0', name='ck_hotel_room_types_capacity'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'name', name='uq_hotel_room_types_name')
    )
    op.create_index(op.f('ix_hotel_room_types_organization_id'), 'hotel_room_types', ['organization_id'], unique=False)
    op.create_index(op.f('ix_hotel_room_types_public_id'), 'hotel_room_types', ['public_id'], unique=True)
    op.create_table('hotel_rooms',
    sa.Column('number', sa.String(length=20), nullable=False),
    sa.Column('room_type_id', sa.Integer(), nullable=False),
    sa.Column('housekeeping_status', sa.String(length=20), server_default='ready', nullable=False),
    sa.Column('housekeeping_note', sa.String(length=255), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("housekeeping_status IN ('clean', 'inspect', 'ready')", name='ck_hotel_rooms_housekeeping_status'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['room_type_id'], ['hotel_room_types.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'number', name='uq_hotel_rooms_number')
    )
    op.create_index(op.f('ix_hotel_rooms_organization_id'), 'hotel_rooms', ['organization_id'], unique=False)
    op.create_index(op.f('ix_hotel_rooms_public_id'), 'hotel_rooms', ['public_id'], unique=True)
    op.create_index(op.f('ix_hotel_rooms_room_type_id'), 'hotel_rooms', ['room_type_id'], unique=False)
    op.create_table('hotel_bookings',
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('guest_name', sa.String(length=160), nullable=False),
    sa.Column('guest_phone', sa.String(length=40), nullable=True),
    sa.Column('guests', sa.Integer(), nullable=False),
    sa.Column('check_in', sa.Date(), nullable=False),
    sa.Column('check_out', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='booked', nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('checked_in_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('checked_out_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('booked', 'checked_in', 'checked_out', 'cancelled')", name='ck_hotel_bookings_status'),
    sa.CheckConstraint('check_out > check_in', name='ck_hotel_bookings_dates'),
    sa.CheckConstraint('guests > 0', name='ck_hotel_bookings_guests'),
    sa.ForeignKeyConstraint(['created_by'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['room_id'], ['hotel_rooms.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_hotel_bookings_organization_id'), 'hotel_bookings', ['organization_id'], unique=False)
    op.create_index(op.f('ix_hotel_bookings_public_id'), 'hotel_bookings', ['public_id'], unique=True)
    op.create_index('ix_hotel_bookings_room_dates', 'hotel_bookings', ['room_id', 'check_in', 'check_out'], unique=False)
    op.create_index('uq_hotel_bookings_one_guest_per_room', 'hotel_bookings', ['room_id'], unique=True, postgresql_where=sa.text("status = 'checked_in'"))
    op.create_table('hotel_orders',
    sa.Column('booking_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=20), nullable=False),
    sa.Column('details', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='new', nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("category IN ('food', 'laundry', 'request')", name='ck_hotel_orders_category'),
    sa.CheckConstraint("status IN ('new', 'in_progress', 'delivered', 'cancelled')", name='ck_hotel_orders_status'),
    sa.ForeignKeyConstraint(['booking_id'], ['hotel_bookings.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.public_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.public_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_hotel_orders_booking_id'), 'hotel_orders', ['booking_id'], unique=False)
    op.create_index(op.f('ix_hotel_orders_organization_id'), 'hotel_orders', ['organization_id'], unique=False)
    op.create_index(op.f('ix_hotel_orders_public_id'), 'hotel_orders', ['public_id'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_hotel_orders_public_id'), table_name='hotel_orders')
    op.drop_index(op.f('ix_hotel_orders_organization_id'), table_name='hotel_orders')
    op.drop_index(op.f('ix_hotel_orders_booking_id'), table_name='hotel_orders')
    op.drop_table('hotel_orders')
    op.drop_index('uq_hotel_bookings_one_guest_per_room', table_name='hotel_bookings', postgresql_where=sa.text("status = 'checked_in'"))
    op.drop_index('ix_hotel_bookings_room_dates', table_name='hotel_bookings')
    op.drop_index(op.f('ix_hotel_bookings_public_id'), table_name='hotel_bookings')
    op.drop_index(op.f('ix_hotel_bookings_organization_id'), table_name='hotel_bookings')
    op.drop_table('hotel_bookings')
    op.drop_index(op.f('ix_hotel_rooms_room_type_id'), table_name='hotel_rooms')
    op.drop_index(op.f('ix_hotel_rooms_public_id'), table_name='hotel_rooms')
    op.drop_index(op.f('ix_hotel_rooms_organization_id'), table_name='hotel_rooms')
    op.drop_table('hotel_rooms')
    op.drop_index(op.f('ix_hotel_room_types_public_id'), table_name='hotel_room_types')
    op.drop_index(op.f('ix_hotel_room_types_organization_id'), table_name='hotel_room_types')
    op.drop_table('hotel_room_types')
