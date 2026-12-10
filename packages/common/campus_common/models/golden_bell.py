from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class GbEvent(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "gb_events"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'scheduled'"),
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    # Worker writes it with the final ranks (one transaction); /results opens after (D45 H5)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # at most one live event (D45 H3): a concurrent second start hits this index
        Index(
            "uq_gb_events_single_live",
            "status",
            unique=True,
            postgresql_where=text("status = 'live'"),
        ),
    )


class GbQuestion(TimestampMixin, Base):
    __tablename__ = "gb_questions"

    event_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("gb_events.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id"), nullable=False)


class GbParticipant(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "gb_participants"

    event_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("gb_events.id"), nullable=False)
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    guest_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    guest_nickname: Mapped[str | None] = mapped_column(String(20), nullable=True)
    final_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_latency_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    final_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eliminated_at_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "(user_id IS NOT NULL AND guest_id IS NULL) OR "
            "(user_id IS NULL AND guest_id IS NOT NULL)",
            name="user_or_guest",
        ),
        Index(
            "uq_gb_participants_event_user",
            "event_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_gb_participants_event_guest",
            "event_id",
            "guest_id",
            unique=True,
            postgresql_where=text("guest_id IS NOT NULL"),
        ),
    )


class GbAnswer(TimestampMixin, Base):
    __tablename__ = "gb_answers"

    participant_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("gb_participants.id"),
        primary_key=True,
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    answer: Mapped[Any] = mapped_column(JSONB, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
