"""add the desktop app's tables: signed-in devices, server invites and rooms

Revision ID: n5i6j7k8l9m0
Revises: m4h5i6j7k8l9
Create Date: 2026-12-28 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'n5i6j7k8l9m0'
down_revision = 'm4h5i6j7k8l9'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if not table_exists('app_session'):
        op.create_table(
            'app_session',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=64), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('last_used_at', sa.DateTime(), nullable=False),
            sa.Column('last_ip', sa.String(length=64), nullable=True),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_app_session_user_id', 'app_session', ['user_id'])
        op.create_index('ix_app_session_token_hash', 'app_session', ['token_hash'], unique=True)
    if not table_exists('server_invite'):
        op.create_table(
            'server_invite',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('code_hash', sa.String(length=64), nullable=False),
            sa.Column('created_by', sa.Integer(), nullable=False),
            sa.Column('permissions', sa.Text(), nullable=True),
            sa.Column('note', sa.String(length=64), nullable=True),
            sa.Column('uses', sa.Integer(), nullable=False),
            sa.Column('max_uses', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['created_by'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_server_invite_code_hash', 'server_invite', ['code_hash'], unique=True)
        op.create_index('ix_server_invite_created_by', 'server_invite', ['created_by'])
    if not table_exists('server_invite_use'):
        op.create_table(
            'server_invite_use',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('invite_id', sa.Integer(), nullable=True),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['invite_id'], ['server_invite.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        for column in ('invite_id', 'user_id', 'ip'):
            op.create_index(f'ix_server_invite_use_{column}', 'server_invite_use', [column])
    if not table_exists('room'):
        op.create_table(
            'room',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=8), nullable=False),
            sa.Column('name', sa.String(length=48), nullable=False),
            sa.Column('topic', sa.String(length=200), nullable=True),
            sa.Column('position', sa.Integer(), nullable=False),
            sa.Column('people_limit', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
    if not table_exists('room_message'):
        op.create_table(
            'room_message',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('room_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('name', sa.String(length=100), nullable=False),
            sa.Column('text', sa.String(length=2000), nullable=False),
            sa.Column('reply_to', sa.Integer(), nullable=True),
            sa.Column('media_type', sa.String(length=8), nullable=True),
            sa.Column('media_id', sa.String(length=32), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('edited_at', sa.DateTime(), nullable=True),
            sa.Column('deleted', sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(['room_id'], ['room.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_room_message_room_id_id', 'room_message', ['room_id', 'id'])
        op.create_index('ix_room_message_user_id', 'room_message', ['user_id'])
        op.create_index('ix_room_message_created_at', 'room_message', ['created_at'])
    if not table_exists('room_read'):
        op.create_table(
            'room_read',
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('room_id', sa.Integer(), nullable=False),
            sa.Column('message_id', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['room_id'], ['room.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('user_id', 'room_id'),
        )


def downgrade():
    for table in ('room_read', 'room_message', 'room', 'server_invite_use', 'server_invite', 'app_session'):
        op.drop_table(table)
