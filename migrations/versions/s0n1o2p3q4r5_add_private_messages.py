"""add private messages between two people in Hearth: their PCs' public keys, the mailbox,
and who may write to whom

Revision ID: s0n1o2p3q4r5
Revises: r9m0n1o2p3q4
Create Date: 2026-12-29 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 's0n1o2p3q4r5'
down_revision = 'r9m0n1o2p3q4'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def user_key(column):
    return sa.ForeignKeyConstraint([column], ['user.id'], ondelete='CASCADE')


def upgrade():
    if not column_exists('user', 'private_from'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.add_column(sa.Column('private_from', sa.String(length=8), nullable=True))
    if not table_exists('private_device'):
        op.create_table(
            'private_device',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('session_id', sa.Integer(), nullable=True),
            sa.Column('name', sa.String(length=64), nullable=False),
            sa.Column('curve', sa.String(length=43), nullable=False),
            sa.Column('ed', sa.String(length=43), nullable=False),
            sa.Column('sig', sa.String(length=86), nullable=False),
            sa.Column('fallback', sa.Text(), nullable=False),
            sa.Column('approvals', sa.Text(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('seen_at', sa.DateTime(), nullable=False),
            user_key('user_id'),
            sa.PrimaryKeyConstraint('id'),
            sqlite_autoincrement=True,
        )
        op.create_index('ix_private_device_user_id', 'private_device', ['user_id'])
        op.create_index('ix_private_device_session_id', 'private_device', ['session_id'])
        op.create_index('ix_private_device_ed', 'private_device', ['ed'], unique=True)
    if not table_exists('private_key'):
        op.create_table(
            'private_key',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('device_id', sa.Integer(), nullable=False),
            sa.Column('key_id', sa.String(length=16), nullable=False),
            sa.Column('key', sa.String(length=43), nullable=False),
            sa.Column('sig', sa.String(length=86), nullable=False),
            sa.ForeignKeyConstraint(['device_id'], ['private_device.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('device_id', 'key_id', name='uq_private_key_device_id_key_id'),
        )
    if not table_exists('private_mail'):
        op.create_table(
            'private_mail',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('to_device', sa.Integer(), nullable=False),
            sa.Column('to_user', sa.Integer(), nullable=False),
            sa.Column('from_user', sa.Integer(), nullable=False),
            sa.Column('from_device', sa.Integer(), nullable=False),
            sa.Column('uid', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.Integer(), nullable=False),
            sa.Column('body', sa.Text(), nullable=False),
            sa.Column('size', sa.Integer(), nullable=False),
            sa.Column('state', sa.String(length=8), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            user_key('to_user'), user_key('from_user'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('to_device', 'from_device', 'uid', name='uq_private_mail_copy'),
            sqlite_autoincrement=True,
        )
        op.create_index('ix_private_mail_to_user', 'private_mail', ['to_user'])
        op.create_index('ix_private_mail_from_user', 'private_mail', ['from_user'])
        op.create_index('ix_private_mail_from_device_state', 'private_mail', ['from_device', 'state'])
        op.create_index('ix_private_mail_created_at', 'private_mail', ['created_at'])
    if not table_exists('private_person'):
        op.create_table(
            'private_person',
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('other_id', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=8), nullable=False),
            user_key('user_id'), user_key('other_id'),
            sa.PrimaryKeyConstraint('user_id', 'other_id'),
        )


def downgrade():
    for name in ('private_person', 'private_mail', 'private_key', 'private_device'):
        if table_exists(name):
            op.drop_table(name)
    if column_exists('user', 'private_from'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('private_from')
