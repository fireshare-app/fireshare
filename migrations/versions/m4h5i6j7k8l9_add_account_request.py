"""add the account_request table

One row per person who asked for an account and is waiting on an administrator
(app/server/fireshare/api/account_requests.py).

Revision ID: m4h5i6j7k8l9
Revises: l3g4h5i6j7k8
Create Date: 2026-12-26 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'm4h5i6j7k8l9'
down_revision = 'l3g4h5i6j7k8'
branch_labels = None
depends_on = None


def table_exists(table_name):
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if not table_exists('account_request'):
        op.create_table(
            'account_request',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('username', sa.String(length=100), nullable=False),
            sa.Column('username_key', sa.String(length=100), nullable=False),
            sa.Column('password', sa.String(length=256), nullable=False),
            sa.Column('display_name', sa.String(length=64), nullable=True),
            sa.Column('bio', sa.String(length=280), nullable=True),
            sa.Column('avatar', sa.LargeBinary(), nullable=True),
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_account_request_username_key', 'account_request', ['username_key'], unique=True)
        op.create_index('ix_account_request_ip', 'account_request', ['ip'])


def downgrade():
    op.drop_table('account_request')
