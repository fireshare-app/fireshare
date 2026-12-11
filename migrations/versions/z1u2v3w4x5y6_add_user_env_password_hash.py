"""add env_password_hash to user

ADMIN_PASSWORD used to be written to the env-managed account on every boot, which
undid any password changed in Fireshare at the next restart. This column holds a
hash of the value last applied, so boot only sets the password when ADMIN_PASSWORD
itself changes. It starts empty: the first boot after upgrading applies
ADMIN_PASSWORD as before and records it.

Revision ID: z1u2v3w4x5y6
Revises: y0t1u2v3w4x5
Create Date: 2026-12-11 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'z1u2v3w4x5y6'
down_revision = 'y0t1u2v3w4x5'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [col['name'] for col in inspector.get_columns(table_name)]
    return column_name in columns


def upgrade():
    if not column_exists('user', 'env_password_hash'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.add_column(sa.Column('env_password_hash', sa.String(length=256), nullable=True))


def downgrade():
    if column_exists('user', 'env_password_hash'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('env_password_hash')
