"""add withheld to collection_video

A public collection lists its videos to everyone. A private (link-only) video can
be in one when someone who could edit it put it there, but a video made private
after it was added was still listed. withheld marks such a link: it is set when a
linked video is made private, and a public collection keeps a withheld private
video from visitors who can't see private media. Adding the video again clears it.

Existing links start not withheld, so every collection shows what it showed before.

Revision ID: b3w4x5y6z7a8
Revises: a2v3w4x5y6z7
Create Date: 2026-12-12 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b3w4x5y6z7a8'
down_revision = 'a2v3w4x5y6z7'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return column_name in [col['name'] for col in inspector.get_columns(table_name)]


def upgrade():
    if not column_exists('collection_video', 'withheld'):
        with op.batch_alter_table('collection_video', schema=None) as batch_op:
            batch_op.add_column(sa.Column('withheld', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    if column_exists('collection_video', 'withheld'):
        with op.batch_alter_table('collection_video', schema=None) as batch_op:
            batch_op.drop_column('withheld')
