"""add video moments

Revision ID: y6u7v8w9x0z1
Revises: x5t6u7v8w9y0
Create Date: 2026-12-31 22:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'y6u7v8w9x0z1'
down_revision = 'x5t6u7v8w9y0'
branch_labels = None
depends_on = None

TABLE = 'video_moment'
INDEX = 'ix_video_moment_video_id'


def _look():
    return sa.inspect(op.get_bind())


def upgrade():
    if TABLE not in _look().get_table_names():
        op.create_table(
            TABLE,
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('video_id', sa.String(length=32), sa.ForeignKey('video.video_id'), nullable=False),
            sa.Column('at', sa.Float(), nullable=False),
            sa.Column('text', sa.String(length=100), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
    if INDEX not in [i['name'] for i in _look().get_indexes(TABLE)]:
        op.create_index(INDEX, TABLE, ['video_id'])


def downgrade():
    if TABLE in _look().get_table_names():
        op.drop_table(TABLE)
