"""add video_hash, and the path a live broadcast streamed to

video_hash holds the other hashes a video's file is known by (video_hashes.py): the
hash an upload had before it was remuxed to faststart, and the hash of a file the
Library tool remuxed, whose video keeps its old id.

live_broadcast.path is the MediaMTX path the stream was published to. Its recording
is found by it, and until now it was worked out from the streamer's account, which
is gone from the row once that account is deleted.

Revision ID: g8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-21 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'g8b9c0d1e2f3'
down_revision = 'f7a8b9c0d1e2'
branch_labels = None
depends_on = None


def table_exists(name):
    return name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    return column_name in [col['name'] for col in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    if not table_exists('video_hash'):
        op.create_table('video_hash',
            sa.Column('hash', sa.String(length=32), nullable=False),
            sa.Column('video_id', sa.String(length=32), nullable=False),
            sa.PrimaryKeyConstraint('hash'),
        )
        op.create_index(op.f('ix_video_hash_video_id'), 'video_hash', ['video_id'], unique=False)

    if table_exists('live_broadcast') and not column_exists('live_broadcast', 'path'):
        with op.batch_alter_table('live_broadcast', schema=None) as batch_op:
            batch_op.add_column(sa.Column('path', sa.String(length=64), nullable=True))
        # Streams open or being saved right now: their accounts are still on the row.
        op.execute("UPDATE live_broadcast SET path = 'live/u' || user_id "
                   "WHERE user_id IS NOT NULL AND status IN ('live', 'processing')")


def downgrade():
    if table_exists('live_broadcast') and column_exists('live_broadcast', 'path'):
        with op.batch_alter_table('live_broadcast', schema=None) as batch_op:
            batch_op.drop_column('path')
    if table_exists('video_hash'):
        op.drop_index(op.f('ix_video_hash_video_id'), table_name='video_hash')
        op.drop_table('video_hash')
