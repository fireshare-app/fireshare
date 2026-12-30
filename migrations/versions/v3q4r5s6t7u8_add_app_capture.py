"""add app_capture

Revision ID: v3q4r5s6t7u8
Revises: u2p3q4r5s6t7
Create Date: 2026-12-29 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'v3q4r5s6t7u8'
down_revision = 'u2p3q4r5s6t7'
branch_labels = None
depends_on = None


def table_exists(table_name):
    """Check if a table exists."""
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if not table_exists('app_capture'):
        op.create_table(
            'app_capture',
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('settings', sa.Text(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('user_id'),
        )


def downgrade():
    if table_exists('app_capture'):
        op.drop_table('app_capture')
