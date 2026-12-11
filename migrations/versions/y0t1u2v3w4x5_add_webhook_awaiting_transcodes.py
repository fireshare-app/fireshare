"""add webhook_awaiting_transcodes to video_info

webhook_pending used to mean only "held for this video's transcodes". It now means
"held", for a private video until it is made public as well, and the wait for
transcodes gets a column of its own. Every video held so far was held for its
transcodes, so they carry that over.

Revision ID: y0t1u2v3w4x5
Revises: x9s0t1u2v3w4
Create Date: 2026-12-10 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'y0t1u2v3w4x5'
down_revision = 'x9s0t1u2v3w4'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    """Check if a column exists in a table."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [col['name'] for col in inspector.get_columns(table_name)]
    return column_name in columns


def upgrade():
    if not column_exists('video_info', 'webhook_awaiting_transcodes'):
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.add_column(sa.Column('webhook_awaiting_transcodes', sa.Boolean(), nullable=True, server_default=sa.false()))
        op.execute(sa.text(
            "UPDATE video_info SET webhook_awaiting_transcodes = webhook_pending "
            "WHERE webhook_pending IS NOT NULL"
        ))


def downgrade():
    if column_exists('video_info', 'webhook_awaiting_transcodes'):
        # The older code knows only the wait for transcodes, and would post a video
        # held for nothing but being private at its next transcode run.
        op.execute(sa.text(
            "UPDATE video_info SET webhook_pending = webhook_awaiting_transcodes "
            "WHERE webhook_pending IS NOT NULL AND webhook_awaiting_transcodes IS NOT NULL"
        ))
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.drop_column('webhook_awaiting_transcodes')
