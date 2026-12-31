"""split Hearth's permissions

Writing in rooms, voice and private messages were part of use_rooms, moderating rooms of
moderate_live_chat, Hearth's limits of manage_rooms, and permanent links of invite_people.
Every account, and every invite that makes accounts, keeps what it had.

Revision ID: x5t6u7v8w9y0
Revises: v3q4r5s6t7u8
Create Date: 2026-12-30 21:00:00.000000

"""
import json

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'x5t6u7v8w9y0'
down_revision = 'v3q4r5s6t7u8'
branch_labels = None
depends_on = None

# Whoever has all of the first gets the second. Written out here, so that this does the same
# whatever becomes of the server's own lists.
SPLIT = (
    ({'use_rooms'}, {'write_in_rooms', 'use_voice', 'private_messages'}),
    ({'use_rooms', 'moderate_live_chat'}, {'moderate_rooms'}),
    ({'manage_rooms'}, {'manage_hearth'}),
    ({'invite_people'}, {'permanent_invites'}),
)
NEW = set().union(*(new for _, new in SPLIT))


def _change(how):
    """Put what `how` makes of each account's and invite's permissions in their place."""
    bind = op.get_bind()
    for table in ('user', 'server_invite'):
        rows = bind.execute(sa.text(f'SELECT id, permissions FROM "{table}" WHERE permissions IS NOT NULL')).fetchall()
        for row_id, raw in rows:
            try:
                had = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(had, list) or not all(isinstance(p, str) for p in had):
                continue
            has = how(set(had))
            if has != set(had):
                bind.execute(sa.text(f'UPDATE "{table}" SET permissions = :p WHERE id = :id'),
                             {'p': json.dumps(sorted(has)), 'id': row_id})


def upgrade():
    _change(lambda had: had.union(*(new for old, new in SPLIT if old <= had)))


def downgrade():
    # An older server ignores them, but would give them out again after the next upgrade.
    _change(lambda had: had - NEW)
