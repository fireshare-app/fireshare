"""index video_info.video_id and image_info.image_id; record scanned file stats

video_info and image_info were looked up by video_id and image_id with no index on
either column, so every such lookup scanned the whole table: the nginx auth check
on each video range request, every Video loaded with its joined info, and the image
scan once per image file.

scan_size and scan_mtime_ns on video and image hold the file's size and modified
time when its id was last hashed from it. A scan that finds the file at the same
path unchanged reuses the id rather than reading 16 MB of every file in the library
again. They start empty, so the first scan after upgrading hashes as before and
records them.

Revision ID: a2v3w4x5y6z7
Revises: z1u2v3w4x5y6
Create Date: 2026-12-12 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a2v3w4x5y6z7'
down_revision = 'z1u2v3w4x5y6'
branch_labels = None
depends_on = None


INDEXES = (
    ('video_info', 'ix_video_info_video_id', 'video_id'),
    ('image_info', 'ix_image_info_image_id', 'image_id'),
)
SCAN_COLUMNS = ('scan_size', 'scan_mtime_ns')


def column_exists(table_name, column_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return column_name in [col['name'] for col in inspector.get_columns(table_name)]


def index_exists(table_name, index_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return index_name in [ix['name'] for ix in inspector.get_indexes(table_name)]


def upgrade():
    for table, index, column in INDEXES:
        if not index_exists(table, index):
            op.create_index(index, table, [column], unique=False)
    for table in ('video', 'image'):
        missing = [c for c in SCAN_COLUMNS if not column_exists(table, c)]
        if missing:
            with op.batch_alter_table(table, schema=None) as batch_op:
                for column in missing:
                    batch_op.add_column(sa.Column(column, sa.BigInteger(), nullable=True))


def downgrade():
    for table in ('video', 'image'):
        present = [c for c in SCAN_COLUMNS if column_exists(table, c)]
        if present:
            with op.batch_alter_table(table, schema=None) as batch_op:
                for column in present:
                    batch_op.drop_column(column)
    for table, index, _column in INDEXES:
        if index_exists(table, index):
            op.drop_index(index, table_name=table)
