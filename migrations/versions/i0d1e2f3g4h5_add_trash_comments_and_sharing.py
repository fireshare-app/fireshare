"""add the trash, comments, share links, stream markers and polls

video and image: deleted_at, deleted_by and trash_path are set while the item is in the
trash. video: source_kind, source_id and source_start say what it was made from, and
source_user_id whose stream it is a clip of.

video_info: comments_off, viewer_tracks and link_access. edit_render: output and
results. live_channel: clips_by. live_broadcast: pinned_message_id
and pinned_by.

New tables: video_comment, video_reaction, share_link, live_marker, live_poll and
live_poll_vote.

Revision ID: i0d1e2f3g4h5
Revises: h9c0d1e2f3g4
Create Date: 2026-12-22 02:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'i0d1e2f3g4h5'
down_revision = 'h9c0d1e2f3g4'
branch_labels = None
depends_on = None


# Plain ADD COLUMNs, with no foreign key constraint: SQLite can only add one by
# rebuilding the table, and nothing enforces it there. Deleting an account clears
# deleted_by in code (account_rows.py).
def _columns():
    trash = lambda: [sa.Column('deleted_at', sa.DateTime(), nullable=True),
                     sa.Column('deleted_by', sa.Integer(), nullable=True),
                     sa.Column('trash_path', sa.String(length=2048), nullable=True)]
    return {
        'video': [sa.Column('source_kind', sa.String(length=16), nullable=True),
                  sa.Column('source_id', sa.String(length=32), nullable=True),
                  sa.Column('source_start', sa.Float(), nullable=True),
                  sa.Column('source_user_id', sa.Integer(), nullable=True)] + trash(),
        'image': trash(),
        'video_info': [sa.Column('comments_off', sa.Boolean(), nullable=False, server_default='0'),
                       sa.Column('viewer_tracks', sa.String(length=200), nullable=True),
                       sa.Column('link_access', sa.String(length=8), nullable=True)],
        'edit_render': [sa.Column('output', sa.String(length=8), nullable=False, server_default='replace'),
                        sa.Column('results', sa.Text(), nullable=True)],
        'live_channel': [sa.Column('clips_by', sa.String(length=12), nullable=True)],
        'live_broadcast': [sa.Column('pinned_message_id', sa.Integer(), nullable=True),
                           sa.Column('pinned_by', sa.String(length=64), nullable=True)],
    }


INDEXES = (
    ('ix_video_source_id', 'video', ['source_id']),
    ('ix_video_source_user_id', 'video', ['source_user_id']),
    ('ix_video_deleted_at', 'video', ['deleted_at']),
    ('ix_image_deleted_at', 'image', ['deleted_at']),
)

TABLES = ('video_comment', 'video_reaction', 'share_link', 'live_marker', 'live_poll', 'live_poll_vote')


def table_exists(table_name):
    return sa.inspect(op.get_bind()).has_table(table_name)


def column_exists(table_name, column_name):
    return column_name in [col['name'] for col in sa.inspect(op.get_bind()).get_columns(table_name)]


def index_exists(table_name, index_name):
    return index_name in [ix['name'] for ix in sa.inspect(op.get_bind()).get_indexes(table_name)]


def _create(name, *columns, indexes=()):
    if not table_exists(name):
        op.create_table(name, *columns)
    for index, cols, unique in indexes:
        if not index_exists(name, index):
            op.create_index(index, name, cols, unique=unique)


def upgrade():
    for table, columns in _columns().items():
        for column in columns:
            if not column_exists(table, column.name):
                op.add_column(table, column)
    for index, table, cols in INDEXES:
        if not index_exists(table, index):
            op.create_index(index, table, cols)

    _create('video_comment',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('video_id', sa.String(length=32), sa.ForeignKey('video.video_id'), nullable=False),
            sa.Column('parent_id', sa.Integer(), sa.ForeignKey('video_comment.id'), nullable=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
            sa.Column('name', sa.String(length=64), nullable=False),
            sa.Column('ip', sa.String(length=64), nullable=True),
            sa.Column('text', sa.String(length=2000), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('edited_at', sa.DateTime(), nullable=True),
            sa.Column('deleted', sa.Boolean(), nullable=False, server_default='0'),
            indexes=(('ix_video_comment_video_id', ['video_id'], False),
                     ('ix_video_comment_parent_id', ['parent_id'], False),
                     ('ix_video_comment_user_id', ['user_id'], False)))
    _create('video_reaction',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('video_id', sa.String(length=32), sa.ForeignKey('video.video_id'), nullable=False),
            sa.Column('kind', sa.String(length=16), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
            sa.Column('visitor', sa.String(length=64), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('video_id', 'kind', 'user_id', name='uq_video_reaction_user'),
            sa.UniqueConstraint('video_id', 'kind', 'visitor', name='uq_video_reaction_visitor'),
            indexes=(('ix_video_reaction_video_id', ['video_id'], False),
                     ('ix_video_reaction_user_id', ['user_id'], False)))
    _create('share_link',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('token', sa.String(length=64), nullable=False),
            sa.Column('video_id', sa.String(length=32), sa.ForeignKey('video.video_id'), nullable=False),
            sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
            sa.Column('name', sa.String(length=100), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
            sa.Column('views', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('last_viewed_at', sa.DateTime(), nullable=True),
            indexes=(('ix_share_link_token', ['token'], True),
                     ('ix_share_link_video_id', ['video_id'], False),
                     ('ix_share_link_created_by', ['created_by'], False)))
    _create('live_marker',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('broadcast_id', sa.String(length=32),
                      sa.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False),
            sa.Column('offset_ms', sa.Integer(), nullable=False),
            sa.Column('label', sa.String(length=100), nullable=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            indexes=(('ix_live_marker_broadcast_offset', ['broadcast_id', 'offset_ms'], False),))
    _create('live_poll',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('broadcast_id', sa.String(length=32),
                      sa.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False),
            sa.Column('offset_ms', sa.Integer(), nullable=False),
            sa.Column('question', sa.String(length=200), nullable=False),
            sa.Column('options', sa.Text(), nullable=False),
            sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('ends_at', sa.DateTime(), nullable=False),
            sa.Column('closed_at', sa.DateTime(), nullable=True),
            indexes=(('ix_live_poll_broadcast_offset', ['broadcast_id', 'offset_ms'], False),))
    _create('live_poll_vote',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('poll_id', sa.Integer(), sa.ForeignKey('live_poll.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
            sa.Column('ip', sa.String(length=64), nullable=True),
            sa.Column('choice', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('poll_id', 'user_id', name='uq_live_poll_vote_user'),
            sa.UniqueConstraint('poll_id', 'ip', name='uq_live_poll_vote_ip'),
            indexes=(('ix_live_poll_vote_poll_id', ['poll_id'], False),))


def downgrade():
    # Rows in the trash would come back as library items whose files are elsewhere:
    # restore or empty the trash before going back.
    for table in reversed(TABLES):
        if table_exists(table):
            op.drop_table(table)
    for index, table, _ in INDEXES:
        if index_exists(table, index):
            op.drop_index(index, table_name=table)
    for table, columns in _columns().items():
        present = [c.name for c in columns if column_exists(table, c.name)]
        if present:
            with op.batch_alter_table(table, schema=None) as batch_op:
                for name in present:
                    batch_op.drop_column(name)
