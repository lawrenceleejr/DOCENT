"""add an admin's private note to federation peers (#96)

Revision ID: a4b5c6d7e8f9
Revises: e1f2a3b4c5d6
Create Date: 2026-12-30
"""
import sqlalchemy as sa

from alembic import op

revision = "a4b5c6d7e8f9"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("federation_peers", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("federation_peers", "notes")
