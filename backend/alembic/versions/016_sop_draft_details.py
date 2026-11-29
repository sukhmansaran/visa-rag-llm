"""SOP drafts: a title and the details they were written from

title: "Master's · Computer Science · University of Toronto", for the list of drafts (a user can keep several).
details: what the user entered for the draft (level, field, experience, goals...), so it can be shown and reused.
Both empty for drafts written before this migration.

Revision ID: 016
Revises: 015
Create Date: 2026-11-29
"""
from alembic import context, op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '016'
down_revision = '015'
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
    existing = _columns('user_documents')
    if 'title' not in existing:
        op.add_column('user_documents', sa.Column('title', sa.String(length=300), nullable=True))
    if 'details' not in existing:
        op.add_column('user_documents', sa.Column('details', sa.JSON(), nullable=True))


def downgrade() -> None:
    existing = _columns('user_documents')
    if 'details' in existing or context.is_offline_mode():
        op.drop_column('user_documents', 'details')
    if 'title' in existing or context.is_offline_mode():
        op.drop_column('user_documents', 'title')
