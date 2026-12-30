"""never give a room message's id out again: what someone has read is kept as one

Revision ID: t1o2p3q4r5s6
Revises: s0n1o2p3q4r5
Create Date: 2026-12-30 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 't1o2p3q4r5s6'
down_revision = 's0n1o2p3q4r5'
branch_labels = None
depends_on = None


def remake(autoincrement):
    """SQLite has this only of a table made with it, so the table is made again, with its
    rows and indexes."""
    made = op.get_bind().execute(sa.text(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'room_message'")).scalar()
    if ('AUTOINCREMENT' in made.upper()) != autoincrement:
        with op.batch_alter_table('room_message', schema=None, recreate='always',
                                  table_kwargs={'sqlite_autoincrement': autoincrement}):
            pass


def upgrade():
    remake(True)


def downgrade():
    remake(False)
