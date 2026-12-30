"""add permanent invites

Revision ID: u2p3q4r5s6t7
Revises: t1o2p3q4r5s6
Create Date: 2026-12-30 13:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'u2p3q4r5s6t7'
down_revision = 't1o2p3q4r5s6'
branch_labels = None
depends_on = None

INDEX = 'ix_server_invite_link'


def _has(kind, name):
    """Whether server_invite has this column or index."""
    look = sa.inspect(op.get_bind())
    return name in [x['name'] for x in (look.get_columns if kind == 'column' else look.get_indexes)('server_invite')]


def upgrade():
    if not _has('column', 'link'):
        op.add_column('server_invite', sa.Column('link', sa.String(length=32), nullable=True))
    if not _has('index', INDEX):
        op.create_index(INDEX, 'server_invite', ['link'], unique=True)


def downgrade():
    # Without a link they would be ordinary invites that never end.
    op.execute("DELETE FROM server_invite WHERE link IS NOT NULL")
    if _has('index', INDEX):
        op.drop_index(INDEX, table_name='server_invite')
    if _has('column', 'link'):
        op.drop_column('server_invite', 'link')
