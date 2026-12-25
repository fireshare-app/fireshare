"""add media_import, credited_to and user.poster_*

media_import is one row per video or image another service asked this library to fetch
(media_import.py). credited_to, on video and image, is the name of whoever posted it,
and image.source_kind says it came here that way. poster_key ties an account to a person
whose posts are saved here (poster_profiles.py).

Revision ID: k2f3g4h5i6j7
Revises: j1e2f3g4h5i6
Create Date: 2026-12-24 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'k2f3g4h5i6j7'
down_revision = 'j1e2f3g4h5i6'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return (table_name in inspector.get_table_names()
            and column_name in [col['name'] for col in inspector.get_columns(table_name)])


def upgrade():
    if not column_exists('video', 'credited_to'):
        with op.batch_alter_table('video', schema=None) as batch_op:
            batch_op.add_column(sa.Column('credited_to', sa.String(length=80), nullable=True))
    if not column_exists('image', 'credited_to'):
        with op.batch_alter_table('image', schema=None) as batch_op:
            batch_op.add_column(sa.Column('source_kind', sa.String(length=16), nullable=True))
            batch_op.add_column(sa.Column('credited_to', sa.String(length=80), nullable=True))
    if not column_exists('user', 'poster_key'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.add_column(sa.Column('poster_key', sa.String(length=64), nullable=True))
            batch_op.add_column(sa.Column('poster_source', sa.String(length=32), nullable=True))
            batch_op.add_column(sa.Column('poster_avatar', sa.String(length=64), nullable=True))
        op.create_index('ix_user_poster_key', 'user', ['poster_key'], unique=True)
    if not table_exists('media_import'):
        op.create_table(
            'media_import',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('source', sa.String(length=64), nullable=False),
            sa.Column('status', sa.String(length=16), nullable=False),
            sa.Column('kind', sa.String(length=8), nullable=False),
            sa.Column('media_id', sa.String(length=32), nullable=True),
            sa.Column('already_there', sa.Boolean(), nullable=False),
            sa.Column('error', sa.String(length=32), nullable=True),
            sa.Column('message', sa.String(length=512), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_media_import_source', 'media_import', ['source'])


def downgrade():
    if column_exists('user', 'poster_key'):
        op.drop_index('ix_user_poster_key', table_name='user')
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('poster_avatar')
            batch_op.drop_column('poster_source')
            batch_op.drop_column('poster_key')
    if table_exists('media_import'):
        op.drop_table('media_import')
    if column_exists('image', 'credited_to'):
        with op.batch_alter_table('image', schema=None) as batch_op:
            batch_op.drop_column('credited_to')
            batch_op.drop_column('source_kind')
    if column_exists('video', 'credited_to'):
        with op.batch_alter_table('video', schema=None) as batch_op:
            batch_op.drop_column('credited_to')
