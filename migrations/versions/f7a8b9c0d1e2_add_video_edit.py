"""add the video editor's edit list and render jobs

video_info.edit holds the editor's edit list (segments in order, the transition
between each pair, and the audio mix) as JSON, for an edit a plain crop can't
express. edit_render records each "Save & render" from the editor, so the editor,
the renders tray and the video cards can follow it from any page.

Revision ID: f7a8b9c0d1e2
Revises: e6z7a8b9c0d1
Create Date: 2026-12-21 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f7a8b9c0d1e2'
down_revision = 'e6z7a8b9c0d1'
branch_labels = None
depends_on = None


def table_exists(name):
    return name in sa.inspect(op.get_bind()).get_table_names()


def column_exists(table_name, column_name):
    return column_name in [col['name'] for col in sa.inspect(op.get_bind()).get_columns(table_name)]


def upgrade():
    if not column_exists('video_info', 'edit'):
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.add_column(sa.Column('edit', sa.Text(), nullable=True))

    if not table_exists('edit_render'):
        op.create_table('edit_render',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('video_id', sa.String(length=32), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('status', sa.String(length=16), nullable=False, server_default='queued'),
            sa.Column('spec', sa.Text(), nullable=True),
            sa.Column('tonemap', sa.String(length=16), nullable=True),
            sa.Column('encoder', sa.String(length=8), nullable=True),
            sa.Column('steps', sa.Text(), nullable=True),
            sa.Column('progress', sa.Text(), nullable=True),
            sa.Column('error', sa.String(length=512), nullable=True),
            sa.Column('log', sa.Text(), nullable=True),
            sa.Column('summary', sa.Text(), nullable=True),
            sa.Column('dismissed', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('worker', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('started_at', sa.DateTime(), nullable=True),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_edit_render_video_id'), 'edit_render', ['video_id'], unique=False)
        op.create_index(op.f('ix_edit_render_user_id'), 'edit_render', ['user_id'], unique=False)


def downgrade():
    if table_exists('edit_render'):
        op.drop_index(op.f('ix_edit_render_user_id'), table_name='edit_render')
        op.drop_index(op.f('ix_edit_render_video_id'), table_name='edit_render')
        op.drop_table('edit_render')
    if column_exists('video_info', 'edit'):
        with op.batch_alter_table('video_info', schema=None) as batch_op:
            batch_op.drop_column('edit')
