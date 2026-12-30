"""add presence to user: how someone chose to be shown in the desktop app

Revision ID: o6j7k8l9m0n1
Revises: n5i6j7k8l9m0
Create Date: 2026-12-28 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'o6j7k8l9m0n1'
down_revision = 'n5i6j7k8l9m0'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    if not column_exists('user', 'presence'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.add_column(sa.Column('presence', sa.String(length=16), nullable=True))


def downgrade():
    if column_exists('user', 'presence'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('presence')
