"""add chat_only to video_info and image_info: sent to a room in the desktop app, and
left out of the website's lists

Revision ID: p7k8l9m0n1o2
Revises: o6j7k8l9m0n1
Create Date: 2026-12-29 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'p7k8l9m0n1o2'
down_revision = 'o6j7k8l9m0n1'
branch_labels = None
depends_on = None

TABLES = ('video_info', 'image_info')


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    return column_name in [c['name'] for c in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    for table in TABLES:
        if not column_exists(table, 'chat_only'):
            with op.batch_alter_table(table, schema=None) as batch_op:
                batch_op.add_column(sa.Column('chat_only', sa.Boolean(), nullable=False, server_default='0'))


def downgrade():
    for table in TABLES:
        if column_exists(table, 'chat_only'):
            with op.batch_alter_table(table, schema=None) as batch_op:
                batch_op.drop_column('chat_only')
