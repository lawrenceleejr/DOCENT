"""add users.time_format, a member's own 12- or 24-hour clock

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-30

Null (the backfill for existing rows) follows the instance default, which is
itself 24-hour until an admin changes it, so nothing looks different after the
upgrade.
"""
import sqlalchemy as sa

from alembic import op

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("time_format", sa.String(length=3), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "time_format")
