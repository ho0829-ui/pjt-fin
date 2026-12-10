"""Golden bell: one live event at a time + finalized_at (D45 H3·H5).

- ``uq_gb_events_single_live``: partial UNIQUE index on ``gb_events (status) WHERE status =
  'live'`` — a second concurrent ``start`` fails with a unique violation (409 another_live).
- ``gb_events.finalized_at``: written by the Worker in the same transaction as the final
  ranks; ``/results`` opens only when ``status = 'ended' AND finalized_at IS NOT NULL``.

Revision ID: 0007_gb_live_finalized
Revises: 0006_ta_messages_conv_idx
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_gb_live_finalized"  # alembic_version.version_num is varchar(32)
down_revision: str | Sequence[str] | None = "0006_ta_messages_conv_idx"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "gb_events",
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_gb_events_single_live",
        "gb_events",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'live'"),
    )


def downgrade() -> None:
    op.drop_index("uq_gb_events_single_live", table_name="gb_events")
    op.drop_column("gb_events", "finalized_at")
