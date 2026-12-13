"""add remote_object for the optional S3 storage tier

Revision ID: w8r9s0t1u2v3
Revises: v7q8r9s0t1u2
Create Date: 2026-12-09 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'w8r9s0t1u2v3'
down_revision = 'v7q8r9s0t1u2'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if table_exists('remote_object'):
        return
    op.create_table(
        'remote_object',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('media_type', sa.String(length=8), nullable=False),
        sa.Column('media_id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=256), nullable=False),
        sa.Column('key', sa.String(length=1024), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('mtime', sa.Float(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('media_type', 'media_id', 'name', name='uq_remote_object_file'),
    )
    op.create_index('ix_remote_object_media_id', 'remote_object', ['media_id'])


def downgrade():
    if table_exists('remote_object'):
        op.drop_index('ix_remote_object_media_id', table_name='remote_object')
        op.drop_table('remote_object')
