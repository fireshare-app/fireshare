"""add collections and per-account watch progress

Revision ID: x9s0t1u2v3w4
Revises: w8r9s0t1u2v3
Create Date: 2026-12-09 12:00:00.000000

"""
import json

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'x9s0t1u2v3w4'
down_revision = 'w8r9s0t1u2v3'
branch_labels = None
depends_on = None


# The Curator preset as it stood before manage_collections joined it. An account
# holding all of these was set up as a curator, so it gets the new key too and
# keeps reading as one in the user list instead of as a custom mix.
OLD_CURATOR = {
    'view_private', 'upload', 'edit_own', 'delete_own', 'edit_any', 'delete_any',
    'manage_tags', 'manage_games', 'transcode', 'manage_library',
}


def table_exists(name):
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if not table_exists('collection'):
        op.create_table('collection',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('uuid', sa.String(length=32), nullable=False),
            sa.Column('title', sa.String(length=128), nullable=False),
            sa.Column('description', sa.String(length=2048), nullable=True),
            sa.Column('access', sa.String(length=16), nullable=False, server_default='private'),
            sa.Column('password_hash', sa.String(length=256), nullable=True),
            sa.Column('audience', sa.String(length=16), nullable=True),
            sa.Column('manual_order', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('thumbnail_version', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('created_by', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['created_by'], ['user.id'], ),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_collection_uuid'), 'collection', ['uuid'], unique=True)
        op.create_index(op.f('ix_collection_created_by'), 'collection', ['created_by'], unique=False)

    if not table_exists('collection_video'):
        op.create_table('collection_video',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('collection_id', sa.Integer(), nullable=False),
            sa.Column('video_id', sa.String(length=32), nullable=False),
            sa.Column('position', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('added_at', sa.DateTime(), nullable=True),
            sa.Column('added_by', sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(['collection_id'], ['collection.id'], ),
            sa.ForeignKeyConstraint(['video_id'], ['video.video_id'], ),
            sa.ForeignKeyConstraint(['added_by'], ['user.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('collection_id', 'video_id'),
        )
        op.create_index(op.f('ix_collection_video_collection_id'), 'collection_video', ['collection_id'], unique=False)
        op.create_index(op.f('ix_collection_video_video_id'), 'collection_video', ['video_id'], unique=False)

    if not table_exists('collection_member'):
        op.create_table('collection_member',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('collection_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['collection_id'], ['collection.id'], ),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('collection_id', 'user_id'),
        )
        op.create_index(op.f('ix_collection_member_collection_id'), 'collection_member', ['collection_id'], unique=False)
        op.create_index(op.f('ix_collection_member_user_id'), 'collection_member', ['user_id'], unique=False)

    if not table_exists('video_watch'):
        op.create_table('video_watch',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('video_id', sa.String(length=32), nullable=False),
            sa.Column('position', sa.Float(), nullable=False, server_default='0'),
            sa.Column('duration', sa.Float(), nullable=True),
            sa.Column('watched', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('watched_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
            sa.ForeignKeyConstraint(['video_id'], ['video.video_id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id', 'video_id'),
        )
        op.create_index(op.f('ix_video_watch_user_id'), 'video_watch', ['user_id'], unique=False)
        op.create_index(op.f('ix_video_watch_video_id'), 'video_watch', ['video_id'], unique=False)

    bind = op.get_bind()
    rows = bind.execute(sa.text('SELECT id, permissions FROM "user" WHERE permissions IS NOT NULL')).fetchall()
    for user_id, raw in rows:
        try:
            granted = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(granted, list) or not OLD_CURATOR.issubset(set(granted)):
            continue
        if 'manage_collections' in granted:
            continue
        bind.execute(
            sa.text('UPDATE "user" SET permissions = :p WHERE id = :id'),
            {'p': json.dumps(sorted(set(granted) | {'manage_collections'})), 'id': user_id},
        )


def downgrade():
    op.drop_index(op.f('ix_video_watch_video_id'), table_name='video_watch')
    op.drop_index(op.f('ix_video_watch_user_id'), table_name='video_watch')
    op.drop_table('video_watch')
    op.drop_index(op.f('ix_collection_member_user_id'), table_name='collection_member')
    op.drop_index(op.f('ix_collection_member_collection_id'), table_name='collection_member')
    op.drop_table('collection_member')
    op.drop_index(op.f('ix_collection_video_video_id'), table_name='collection_video')
    op.drop_index(op.f('ix_collection_video_collection_id'), table_name='collection_video')
    op.drop_table('collection_video')
    op.drop_index(op.f('ix_collection_created_by'), table_name='collection')
    op.drop_index(op.f('ix_collection_uuid'), table_name='collection')
    op.drop_table('collection')
