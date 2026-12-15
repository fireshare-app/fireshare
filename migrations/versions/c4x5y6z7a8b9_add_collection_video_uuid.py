"""add uuid to collection_video

A collection page used to be given each video's own id, and with it the
video's /w/ link, which opens it for anyone outside the collection. Each link
now has a random id of its own, which is all the page is given: it asks for the
video's poster, files, streams, views and watch record by that, and the server
looks the video up from it.

Existing links get a random id each.

Revision ID: c4x5y6z7a8b9
Revises: b3w4x5y6z7a8
Create Date: 2026-12-15 12:00:00.000000

"""
import uuid

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4x5y6z7a8b9'
down_revision = 'b3w4x5y6z7a8'
branch_labels = None
depends_on = None

INDEX = 'ix_collection_video_uuid'


def column_exists(table_name, column_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return column_name in [col['name'] for col in inspector.get_columns(table_name)]


def index_exists(table_name, index_name):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return index_name in [ix['name'] for ix in inspector.get_indexes(table_name)]


def upgrade():
    if not column_exists('collection_video', 'uuid'):
        with op.batch_alter_table('collection_video', schema=None) as batch_op:
            batch_op.add_column(sa.Column('uuid', sa.String(length=32), nullable=True))

    bind = op.get_bind()
    missing = bind.execute(sa.text('SELECT id FROM collection_video WHERE uuid IS NULL')).fetchall()
    for (row_id,) in missing:
        bind.execute(sa.text('UPDATE collection_video SET uuid = :uuid WHERE id = :id'),
                     {'uuid': uuid.uuid4().hex, 'id': row_id})

    with op.batch_alter_table('collection_video', schema=None) as batch_op:
        batch_op.alter_column('uuid', existing_type=sa.String(length=32), nullable=False)
    if not index_exists('collection_video', INDEX):
        op.create_index(INDEX, 'collection_video', ['uuid'], unique=True)


def downgrade():
    if index_exists('collection_video', INDEX):
        op.drop_index(INDEX, table_name='collection_video')
    if column_exists('collection_video', 'uuid'):
        with op.batch_alter_table('collection_video', schema=None) as batch_op:
            batch_op.drop_column('uuid')
