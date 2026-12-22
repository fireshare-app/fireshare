"""add custom_tag.game_id and user.storage_limit_bytes

custom_tag.game_id is the game a tag belongs to, which the tag pickers and the Tags
page group it under. Empty for a general tag, as every tag is to begin with.

user.storage_limit_bytes is how much an account's uploads may take up. Empty means
the server's default for accounts (app_config.default_user_storage_limit_gb), and 0
means no limit.

Revision ID: h9c0d1e2f3g4
Revises: g8b9c0d1e2f3
Create Date: 2026-12-21 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'h9c0d1e2f3g4'
down_revision = 'g8b9c0d1e2f3'
branch_labels = None
depends_on = None


def column_exists(table_name, column_name):
    return column_name in [col['name'] for col in sa.inspect(op.get_bind()).get_columns(table_name)]


def index_exists(table_name, index_name):
    return index_name in [ix['name'] for ix in sa.inspect(op.get_bind()).get_indexes(table_name)]


def upgrade():
    # A plain ADD COLUMN, with no foreign key constraint: SQLite can only add one
    # by rebuilding the table, and nothing enforces it there anyway. Deleting a
    # game clears the column in code (api/game.py).
    if not column_exists('custom_tag', 'game_id'):
        op.add_column('custom_tag', sa.Column('game_id', sa.Integer(), nullable=True))
    if not index_exists('custom_tag', 'ix_custom_tag_game_id'):
        op.create_index('ix_custom_tag_game_id', 'custom_tag', ['game_id'])
    if not column_exists('user', 'storage_limit_bytes'):
        op.add_column('user', sa.Column('storage_limit_bytes', sa.BigInteger(), nullable=True))


def downgrade():
    if index_exists('custom_tag', 'ix_custom_tag_game_id'):
        op.drop_index('ix_custom_tag_game_id', table_name='custom_tag')
    if column_exists('custom_tag', 'game_id'):
        with op.batch_alter_table('custom_tag', schema=None) as batch_op:
            batch_op.drop_column('game_id')
    if column_exists('user', 'storage_limit_bytes'):
        with op.batch_alter_table('user', schema=None) as batch_op:
            batch_op.drop_column('storage_limit_bytes')
