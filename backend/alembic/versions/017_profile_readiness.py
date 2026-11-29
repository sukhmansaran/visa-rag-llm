"""Profile details for the study permit readiness check

The readiness check (app/services/readiness.py) replaces the old "visa risk" score, whose thresholds had no source.
It compares the student's own figures with the verified rules in ircc_rules.yaml, so the profile keeps them:

  family_members          people coming to Canada, the student included (proof of funds by family size)
  first_year_tuition_cad  first-year tuition from the letter of acceptance
  transport_cad           travel to Canada (optional; added to the funds needed)
  funds_available_cad     money the student can show
  study_province          two-letter code (QC uses Quebec's own amounts)
  school_type             "public" or "private" (master's and PhD: provincial attestation letter or not)
  has_pal                 whether the student already has a provincial attestation letter
  pal_exemption           an exemption from the rules' list, if one applies
  birth_year              biometrics are not given under 14 or over 79

All empty for existing profiles: the check then asks for what it needs.

Revision ID: 017
Revises: 016
Create Date: 2026-11-29
"""
from alembic import context, op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '017'
down_revision = '016'
branch_labels = None
depends_on = None

COLUMNS = [
    ('family_members', sa.Integer()),
    ('first_year_tuition_cad', sa.Float()),
    ('transport_cad', sa.Float()),
    ('funds_available_cad', sa.Float()),
    ('study_province', sa.String(length=2)),
    ('school_type', sa.String(length=10)),
    ('has_pal', sa.Boolean()),
    ('pal_exemption', sa.String(length=80)),
    ('birth_year', sa.Integer()),
]


def _columns(table: str) -> set:
    if context.is_offline_mode():
        return set()
    rows = op.get_bind().execute(sa.text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=:t"
    ), {"t": table})
    return {row[0] for row in rows}


def upgrade() -> None:
    existing = _columns('profiles')
    for name, kind in COLUMNS:
        if name not in existing:
            op.add_column('profiles', sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    existing = _columns('profiles')
    for name, _ in reversed(COLUMNS):
        if name in existing or context.is_offline_mode():
            op.drop_column('profiles', name)
