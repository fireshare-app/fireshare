"""add files in private messages: the encrypted files that wait, how much each person sent in
a day, which PCs can take files, and which file comes with which message

Revision ID: w4r5s6t7u8v9
Revises: v3q4r5s6t7u8
Create Date: 2026-12-30 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'w4r5s6t7u8v9'
down_revision = 'v3q4r5s6t7u8'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def user_key(column):
    return sa.ForeignKeyConstraint([column], ['user.id'], ondelete='CASCADE')


def upgrade():
    # Added as they are, without making the tables anew: that would lose AUTOINCREMENT.
    if not column_exists('private_device', 'files'):
        op.add_column('private_device', sa.Column('files', sa.Boolean(), nullable=False, server_default=sa.false()))
    if not column_exists('private_mail', 'file'):
        op.add_column('private_mail', sa.Column('file', sa.String(length=32), nullable=True))
        op.create_index('ix_private_mail_file', 'private_mail', ['file'])
    if not column_exists('private_mail', 'fetched'):
        op.add_column('private_mail', sa.Column('fetched', sa.BigInteger(), nullable=False, server_default='0'))
    if not table_exists('private_file'):
        op.create_table(
            'private_file',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('from_user', sa.Integer(), nullable=False),
            sa.Column('from_device', sa.Integer(), nullable=False),
            sa.Column('to_user', sa.Integer(), nullable=False),
            sa.Column('uid', sa.String(length=32), nullable=True),
            sa.Column('size', sa.BigInteger(), nullable=False),
            sa.Column('cost', sa.BigInteger(), nullable=False),
            sa.Column('state', sa.String(length=10), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('active_at', sa.DateTime(), nullable=False),
            user_key('from_user'), user_key('to_user'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_private_file_from_user', 'private_file', ['from_user'])
        op.create_index('ix_private_file_to_user', 'private_file', ['to_user'])
    if not table_exists('private_traffic'):
        op.create_table(
            'private_traffic',
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('hour', sa.DateTime(), nullable=False),
            sa.Column('bytes', sa.BigInteger(), nullable=False),
            user_key('user_id'),
            sa.PrimaryKeyConstraint('user_id', 'hour'),
        )


def downgrade():
    for name in ('private_traffic', 'private_file'):
        if table_exists(name):
            op.drop_table(name)
    if column_exists('private_mail', 'file'):
        op.drop_index('ix_private_mail_file', 'private_mail')
    for table, name in (('private_mail', 'file'), ('private_mail', 'fetched'), ('private_device', 'files')):
        if column_exists(table, name):
            op.execute(f'ALTER TABLE {table} DROP COLUMN {name}')
