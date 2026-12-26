"""add the quick_share tables

quick_share is one row per video or image uploaded through Quick Share
(app/server/fireshare/quick_share.py). The others hold its reports, the uploads each
address started, the addresses that may not upload, and what was sent each month.

Revision ID: l3g4h5i6j7k8
Revises: k2f3g4h5i6j7
Create Date: 2026-12-25 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'l3g4h5i6j7k8'
down_revision = 'k2f3g4h5i6j7'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if not table_exists('quick_share'):
        op.create_table(
            'quick_share',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('code', sa.String(length=12), nullable=False),
            sa.Column('folder', sa.String(length=32), nullable=False),
            sa.Column('key_hash', sa.String(length=64), nullable=False),
            sa.Column('kind', sa.String(length=8), nullable=False),
            sa.Column('status', sa.String(length=12), nullable=False),
            sa.Column('name', sa.String(length=160), nullable=False),
            sa.Column('extension', sa.String(length=8), nullable=False),
            sa.Column('size', sa.BigInteger(), nullable=False),
            sa.Column('width', sa.Integer(), nullable=True),
            sa.Column('height', sa.Integer(), nullable=True),
            sa.Column('duration', sa.Float(), nullable=True),
            sa.Column('ip', sa.String(length=64), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('active_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=True),
            sa.Column('views', sa.Integer(), nullable=False),
            sa.Column('sent_total', sa.BigInteger(), nullable=False),
            sa.Column('sent_today', sa.BigInteger(), nullable=False),
            sa.Column('sent_day', sa.String(length=10), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_quick_share_code', 'quick_share', ['code'], unique=True)
        op.create_index('ix_quick_share_folder', 'quick_share', ['folder'], unique=True)
        op.create_index('ix_quick_share_ip', 'quick_share', ['ip'])
        op.create_index('ix_quick_share_expires_at', 'quick_share', ['expires_at'])
    if not table_exists('quick_share_report'):
        op.create_table(
            'quick_share_report',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('share_id', sa.Integer(), nullable=False),
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('reason', sa.String(length=300), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['share_id'], ['quick_share.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('share_id', 'ip', name='uq_quick_share_report'),
        )
        op.create_index('ix_quick_share_report_share_id', 'quick_share_report', ['share_id'])
    if not table_exists('quick_share_upload'):
        op.create_table(
            'quick_share_upload',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_quick_share_upload_ip', 'quick_share_upload', ['ip'])
        op.create_index('ix_quick_share_upload_created_at', 'quick_share_upload', ['created_at'])
    if not table_exists('quick_share_block'):
        op.create_table(
            'quick_share_block',
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('ip'),
        )
    if not table_exists('quick_share_traffic'):
        op.create_table(
            'quick_share_traffic',
            sa.Column('month', sa.String(length=7), nullable=False),
            sa.Column('sent', sa.BigInteger(), nullable=False),
            sa.PrimaryKeyConstraint('month'),
        )


def downgrade():
    for table in ('quick_share_traffic', 'quick_share_block', 'quick_share_upload',
                  'quick_share_report', 'quick_share'):
        if table_exists(table):
            op.drop_table(table)
