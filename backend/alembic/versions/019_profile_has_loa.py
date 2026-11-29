"""Profile: has_loa, for the readiness check's letter-of-acceptance item

The item appears only when the owner has added a letter_of_acceptance section to ircc_rules.yaml (the system never
writes rules). Empty for existing profiles.

Revision ID: 019
Revises: 018
Create Date: 2026-11-29
"""
from alembic import context, op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '019'
down_revision = '018'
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
    if 'has_loa' not in _columns('profiles'):
        op.add_column('profiles', sa.Column('has_loa', sa.Boolean(), nullable=True))


def downgrade() -> None:
    if 'has_loa' in _columns('profiles') or context.is_offline_mode():
        op.drop_column('profiles', 'has_loa')
