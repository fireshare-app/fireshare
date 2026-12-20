"""add live streaming tables

Live streaming keeps its broadcasts, their chat and the chat's timeouts and bans
in tables of their own. A broadcast's VOD is not a library video: its files live
under <processed>/streams, outside the video folders, so a library scan never sees
them, and they are played only from the live room.

Revision ID: d5y6z7a8b9c0
Revises: c4x5y6z7a8b9
Create Date: 2026-12-20 19:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd5y6z7a8b9c0'
down_revision = 'c4x5y6z7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'live_broadcast',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='live'),
        sa.Column('title', sa.String(length=256), nullable=True),
        sa.Column('game', sa.String(length=256), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('duration', sa.Float(), nullable=True),
        sa.Column('save', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('gap_ms', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('emoji_only', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('slow_mode', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('guests_can_chat', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('views', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('peak_viewers', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('file_size', sa.BigInteger(), nullable=True),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
    )
    op.create_index('ix_live_broadcast_status', 'live_broadcast', ['status'])

    op.create_table(
        'live_chat_message',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('broadcast_id', sa.String(length=32),
                  sa.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False),
        sa.Column('offset_ms', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
        sa.Column('name', sa.String(length=64), nullable=False),
        sa.Column('role', sa.String(length=8), nullable=False, server_default='user'),
        sa.Column('ip', sa.String(length=64), nullable=True),
        sa.Column('text', sa.String(length=500), nullable=False),
        sa.Column('deleted', sa.Boolean(), nullable=False, server_default='0'),
    )
    op.create_index('ix_live_chat_message_broadcast_offset', 'live_chat_message', ['broadcast_id', 'offset_ms'])

    op.create_table(
        'live_chat_restriction',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=True),
        sa.Column('ip', sa.String(length=64), nullable=True),
        sa.Column('name', sa.String(length=64), nullable=True),
        sa.Column('until', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
    )
    op.create_index('ix_live_chat_restriction_user_id', 'live_chat_restriction', ['user_id'])
    op.create_index('ix_live_chat_restriction_ip', 'live_chat_restriction', ['ip'])


def downgrade():
    op.drop_index('ix_live_chat_restriction_ip', table_name='live_chat_restriction')
    op.drop_index('ix_live_chat_restriction_user_id', table_name='live_chat_restriction')
    op.drop_table('live_chat_restriction')
    op.drop_index('ix_live_chat_message_broadcast_offset', table_name='live_chat_message')
    op.drop_table('live_chat_message')
    op.drop_index('ix_live_broadcast_status', table_name='live_broadcast')
    op.drop_table('live_broadcast')
