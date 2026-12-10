"""Add experiments.sources (front matter sources: title, url, license) — F-TA-2.

Revision ID: 0005_experiment_sources
Revises: 0004_experiment_content
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_experiment_sources"
down_revision: str | Sequence[str] | None = "0004_experiment_content"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "experiments",
        sa.Column(
            "sources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("experiments", "sources")
