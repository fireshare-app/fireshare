"""add derived_codecs to video_info

The player picks a quality by what each file is, and screens out what the device
can't decode. A transcode is H.264 or AV1 depending on the encoder that made it, and
a crop of a video an MP4 can't hold (VP8, DivX 3, ProRes) is re-encoded to H.264,
so the codec of each derived file is recorded as it is made: JSON, by name.

Existing rows start empty. The scheduled transcode run fills in the transcodes and
SDR copies already on disk; until then they are described as H.264, as before.

Revision ID: c4x5y6z7a8b9
Revises: b3w4x5y6z7a8
Create Date: 2026-12-13 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4x5y6z7a8b9'
down_revision = 'b3w4x5y6z7a8'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return column_name in [col['name'] for col in inspector.get_columns(table_name)]


def upgrade():
    if not column_exists('video_info', 'derived_codecs'):
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.add_column(sa.Column('derived_codecs', sa.Text(), nullable=True))


def downgrade():
    if column_exists('video_info', 'derived_codecs'):
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.drop_column('derived_codecs')
