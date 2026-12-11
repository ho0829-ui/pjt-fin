"""Index ta_messages (conversation_id, created_at) — F-TA-3 conversation lookup and history.

Revision ID: 0006_ta_messages_conv_idx
Revises: 0005_experiment_sources
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_ta_messages_conv_idx"  # alembic_version.version_num is varchar(32)
down_revision: str | Sequence[str] | None = "0005_experiment_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_ta_messages_conversation_created",
        "ta_messages",
        ["conversation_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ta_messages_conversation_created", table_name="ta_messages")
