"""add laboratory venue type (#60)

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-30

Add-only enum extension. No data statement uses the new value, so this is
safe to apply in the same transaction that creates it.
"""
from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE venue_type ADD VALUE IF NOT EXISTS 'laboratory' AFTER 'university'")


def downgrade() -> None:
    # Postgres can't drop enum values; leaving it is harmless.
    pass
