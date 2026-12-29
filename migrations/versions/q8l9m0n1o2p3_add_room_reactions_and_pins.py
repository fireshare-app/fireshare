"""add room_reaction, and pinned_at to room_message

Revision ID: q8l9m0n1o2p3
Revises: p7k8l9m0n1o2
Create Date: 2026-12-29 13:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'q8l9m0n1o2p3'
down_revision = 'p7k8l9m0n1o2'
branch_labels = None
depends_on = None


def table_exists(table_name):
    """Check if a table exists."""
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    if not column_exists('room_message', 'pinned_at'):
        with op.batch_alter_table('room_message', schema=None) as batch_op:
            batch_op.add_column(sa.Column('pinned_at', sa.DateTime(), nullable=True))
    if not table_exists('room_reaction'):
        op.create_table(
            'room_reaction',
            sa.Column('message_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('emoji', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['message_id'], ['room_message.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('message_id', 'user_id', 'emoji'),
        )
        op.create_index('ix_room_reaction_user_id', 'room_reaction', ['user_id'])


def downgrade():
    if table_exists('room_reaction'):
        op.drop_table('room_reaction')
    if column_exists('room_message', 'pinned_at'):
        with op.batch_alter_table('room_message', schema=None) as batch_op:
            batch_op.drop_column('pinned_at')
