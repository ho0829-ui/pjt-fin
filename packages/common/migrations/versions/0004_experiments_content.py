"""Add content markdown column to experiments table.

Revision ID: 0004_experiments_content
Revises: 0003_progress_attempt_nullable
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_experiments_content"
down_revision: str | Sequence[str] | None = "0003_progress_attempt_nullable"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "experiments",
        sa.Column("content", sa.Text(), server_default=sa.text("''"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("experiments", "content")
