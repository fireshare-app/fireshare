"""add live_broadcast.recording_stopped_at, stream_id and part

recording_stopped_at is when the live service stopped recording a stream because the
server had no storage left. The stream went on, and its VOD ends there.

stream_id and part are for a long stream saved as several VODs: the id its first part
has, and which part this one is. Both are null for a stream in one piece.

Revision ID: j1e2f3g4h5i6
Revises: i0d1e2f3g4h5
Create Date: 2026-12-23 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'j1e2f3g4h5i6'
down_revision = 'i0d1e2f3g4h5'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return (table_name in inspector.get_table_names()
            and column_name in [col['name'] for col in inspector.get_columns(table_name)])


def _columns():
    return [sa.Column('recording_stopped_at', sa.DateTime(), nullable=True),
            sa.Column('stream_id', sa.String(length=32), nullable=True),
            sa.Column('part', sa.Integer(), nullable=True)]


def upgrade():
    new = [c for c in _columns() if not column_exists('live_broadcast', c.name)]
    if new:
        with op.batch_alter_table('live_broadcast', schema=None) as batch_op:
            for column in new:
                batch_op.add_column(column)


def downgrade():
    there = [c.name for c in _columns() if column_exists('live_broadcast', c.name)]
    if there:
        with op.batch_alter_table('live_broadcast', schema=None) as batch_op:
            for name in there:
                batch_op.drop_column(name)
