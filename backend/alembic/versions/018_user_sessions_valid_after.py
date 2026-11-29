"""Users: sessions_valid_after, to end every session at once

Set by a password change and by "sign out everywhere" (app/api/v1/account.py). Tokens record when they were issued
("issued"); one issued before this moment is refused for API calls and for renewing the session. Empty for every user
until they use one of the two, so no one is signed out by this migration.

Revision ID: 018
Revises: 017
Create Date: 2026-11-29
"""
from alembic import context, op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '018'
down_revision = '017'
branch_labels = None
depends_on = None


def _columns(table: str) -> set:
    if context.is_offline_mode():
        return set()
    rows = op.get_bind().execute(sa.text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=:t"
    ), {"t": table})
    return {row[0] for row in rows}


def upgrade() -> None:
    if 'sessions_valid_after' not in _columns('users'):
        op.add_column('users', sa.Column('sessions_valid_after', sa.DateTime(), nullable=True))


def downgrade() -> None:
    if 'sessions_valid_after' in _columns('users') or context.is_offline_mode():
        op.drop_column('users', 'sessions_valid_after')
