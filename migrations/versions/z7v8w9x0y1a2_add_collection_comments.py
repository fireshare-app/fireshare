"""add collection comments

collection_comment: comments under a video in one collection, apart from the video's own.
collection: comments_off.

Revision ID: z7v8w9x0y1a2
Revises: y6u7v8w9x0z1
Create Date: 2026-12-31 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'z7v8w9x0y1a2'
down_revision = 'y6u7v8w9x0z1'
branch_labels = None
depends_on = None

TABLE = 'collection_comment'
INDEXES = {
    'ix_collection_comment_place': ['collection_id', 'video_id'],
    'ix_collection_comment_video_id': ['video_id'],
    'ix_collection_comment_parent_id': ['parent_id'],
    'ix_collection_comment_user_id': ['user_id'],
}


def _look():
    return sa.inspect(op.get_bind())


def _has_switch():
    return 'comments_off' in [c['name'] for c in _look().get_columns('collection')]


def upgrade():
    if TABLE not in _look().get_table_names():
        op.create_table(
            TABLE,
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('collection_id', sa.Integer(), sa.ForeignKey('collection.id'), nullable=False),
            sa.Column('video_id', sa.String(length=32), sa.ForeignKey('video.video_id'), nullable=False),
            sa.Column('parent_id', sa.Integer(), sa.ForeignKey('collection_comment.id'), nullable=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
            sa.Column('name', sa.String(length=64), nullable=False),
            sa.Column('ip', sa.String(length=64), nullable=True),
            sa.Column('text', sa.String(length=2000), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('edited_at', sa.DateTime(), nullable=True),
            sa.Column('deleted', sa.Boolean(), nullable=False, server_default='0'),
        )
    there = [i['name'] for i in _look().get_indexes(TABLE)]
    for name, columns in INDEXES.items():
        if name not in there:
            op.create_index(name, TABLE, columns)
    if not _has_switch():
        op.add_column('collection', sa.Column('comments_off', sa.Boolean(), nullable=False, server_default='0'))


def downgrade():
    if _has_switch():
        with op.batch_alter_table('collection') as batch:
            batch.drop_column('comments_off')
    if TABLE in _look().get_table_names():
        op.drop_table(TABLE)
