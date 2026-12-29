"""add avatar_animated to user

Revision ID: r9m0n1o2p3q4
Revises: q8l9m0n1o2p3
Create Date: 2026-12-29 17:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'r9m0n1o2p3q4'
down_revision = 'q8l9m0n1o2p3'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    if not column_exists('user', 'avatar_animated'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.add_column(sa.Column('avatar_animated', sa.Boolean(), nullable=False, server_default='0'))


def downgrade():
    if column_exists('user', 'avatar_animated'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('avatar_animated')
