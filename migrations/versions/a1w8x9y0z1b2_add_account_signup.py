"""let people create accounts themselves

account_signup: the address each of those accounts was made from, which the limits count by
(app/server/fireshare/signup.py).
account_request: reason (why one waits while the server is open to anyone) and claim_hash
(what Hearth signs in with once it is approved).

Revision ID: a1w8x9y0z1b2
Revises: z7v8w9x0y1a2
Create Date: 2027-01-01 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1w8x9y0z1b2'
down_revision = 'z7v8w9x0y1a2'
branch_labels = None
depends_on = None

TABLE = 'account_signup'
COLUMNS = ('user_id', 'ip', 'created_at', 'claim_hash')
CLAIM_INDEX = 'ix_account_request_claim_hash'


def _look():
    return sa.inspect(op.get_bind())


def _columns():
    return [c['name'] for c in _look().get_columns('account_request')]


def _indexes(table):
    return [i['name'] for i in _look().get_indexes(table)]


def upgrade():
    if TABLE not in _look().get_table_names():
        op.create_table(
            TABLE,
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
            sa.Column('ip', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('approved', sa.Boolean(), nullable=False, server_default='0'),
            sa.Column('removed_at', sa.DateTime(), nullable=True),
            sa.Column('claim_hash', sa.String(length=64), nullable=True),
            sa.Column('claim_until', sa.DateTime(), nullable=True),
            sa.Column('password_mark', sa.String(length=16), nullable=True),
        )
    for column in COLUMNS:
        if f'ix_{TABLE}_{column}' not in _indexes(TABLE):
            op.create_index(f'ix_{TABLE}_{column}', TABLE, [column])
    if 'reason' not in _columns():
        op.add_column('account_request', sa.Column('reason', sa.String(length=16), nullable=True))
    if 'claim_hash' not in _columns():
        op.add_column('account_request', sa.Column('claim_hash', sa.String(length=64), nullable=True))
    if CLAIM_INDEX not in _indexes('account_request'):
        op.create_index(CLAIM_INDEX, 'account_request', ['claim_hash'])


def downgrade():
    if CLAIM_INDEX in _indexes('account_request'):
        op.drop_index(CLAIM_INDEX, 'account_request')
    there = [c for c in ('claim_hash', 'reason') if c in _columns()]
    if there:
        with op.batch_alter_table('account_request') as batch:
            for column in there:
                batch.drop_column(column)
    if TABLE in _look().get_table_names():
        op.drop_table(TABLE)
