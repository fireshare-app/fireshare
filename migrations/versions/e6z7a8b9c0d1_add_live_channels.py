"""add live channels: a room and a stream key for each account that streams

More than one account may stream, each to a room of its own. A channel holds an
account's stream key, its room's private link and who may watch, whether guests
may chat there, and the title and game its next stream starts with. A broadcast
now records whose stream it was, when the game came from the library or
SteamGridDB which game, and how much watching it had in all (viewer_seconds).

Revision ID: e6z7a8b9c0d1
Revises: d5y6z7a8b9c0
Create Date: 2026-12-20 23:00:00.000000

"""
import json
import os

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e6z7a8b9c0d1'
down_revision = 'd5y6z7a8b9c0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'live_channel',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('stream_key', sa.String(length=64), nullable=False),
        sa.Column('room_token', sa.String(length=32), nullable=False),
        sa.Column('ticket_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('access', sa.String(length=8), nullable=False, server_default='public'),
        sa.Column('title', sa.String(length=256), nullable=True),
        sa.Column('game', sa.String(length=256), nullable=True),
        sa.Column('game_id', sa.Integer(), sa.ForeignKey('game_metadata.id', ondelete='SET NULL'), nullable=True),
        sa.Column('save_next', sa.Boolean(), nullable=True),
        sa.Column('guests_can_chat', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_live_channel_stream_key', 'live_channel', ['stream_key'], unique=True)

    with op.batch_alter_table('live_broadcast') as batch:
        batch.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('game_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('viewer_seconds', sa.Float(), nullable=False, server_default='0'))
        batch.create_foreign_key('fk_live_broadcast_user_id', 'user', ['user_id'], ['id'], ondelete='SET NULL')
        batch.create_foreign_key('fk_live_broadcast_game_id', 'game_metadata', ['game_id'], ['id'],
                                 ondelete='SET NULL')
        batch.create_index('ix_live_broadcast_user_id', ['user_id'])

    # Streams saved by the single-streamer version were that streamer's: the one
    # Settings or LIVE_STREAMER named, or else the first administrator. Without an
    # owner, a room's lists would never show them.
    conn = op.get_bind()
    uid = _legacy_streamer(conn)
    if uid is not None:
        conn.execute(sa.text('UPDATE live_broadcast SET user_id = :uid WHERE user_id IS NULL'), {'uid': uid})


def _legacy_streamer(conn):
    name = os.getenv('LIVE_STREAMER', '').strip()
    if not name:
        try:
            from flask import current_app
            path = current_app.config['PATHS']['data'] / 'config.json'
            with open(path) as f:
                section = (json.load(f) or {}).get('live_streaming') or {}
            name = str(section.get('streamer') or '').strip()
        except Exception:
            name = ''
    if name:
        row = conn.execute(sa.text('SELECT id FROM "user" WHERE lower(username) = :n'),
                           {'n': name.lower()}).first()
        if row is not None:
            return row[0]
    row = conn.execute(sa.text('SELECT id FROM "user" WHERE admin = 1 ORDER BY id LIMIT 1')).first()
    return row[0] if row is not None else None


def downgrade():
    with op.batch_alter_table('live_broadcast') as batch:
        batch.drop_index('ix_live_broadcast_user_id')
        batch.drop_constraint('fk_live_broadcast_game_id', type_='foreignkey')
        batch.drop_constraint('fk_live_broadcast_user_id', type_='foreignkey')
        batch.drop_column('viewer_seconds')
        batch.drop_column('game_id')
        batch.drop_column('user_id')
    op.drop_index('ix_live_channel_stream_key', table_name='live_channel')
    op.drop_table('live_channel')
