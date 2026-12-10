"""Make experiment_progress.best_score and quiz_attempts.elapsed_ms nullable.

Revision ID: 0003_progress_attempt_nullable
Revises: 0002_ai_vector_tables
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_progress_attempt_nullable"
down_revision: str | Sequence[str] | None = "0002_ai_vector_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "experiment_progress",
        "best_score",
        existing_type=sa.Integer(),
        nullable=True,
        server_default=None,
    )
    op.alter_column(
        "quiz_attempts",
        "elapsed_ms",
        existing_type=sa.Integer(),
        nullable=True,
    )


def downgrade() -> None:
    op.execute("UPDATE quiz_attempts SET elapsed_ms = 0 WHERE elapsed_ms IS NULL")
    op.alter_column(
        "quiz_attempts",
        "elapsed_ms",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.execute("UPDATE experiment_progress SET best_score = 0 WHERE best_score IS NULL")
    op.alter_column(
        "experiment_progress",
        "best_score",
        existing_type=sa.Integer(),
        nullable=False,
        server_default=sa.text("0"),
    )
