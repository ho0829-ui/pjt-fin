from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class AdvisorAssignment(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "advisor_assignments"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    experiment_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("experiments.id"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    simulator_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    misconception_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    misconception: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'assigned'"),
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    agent_run_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("agent_runs.id"),
        nullable=True,
    )


class ReviewSchedule(TimestampMixin, Base):
    __tablename__ = "review_schedules"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    concept_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("concepts.id"), primary_key=True)
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    ease: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("2.5"))
    streak: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
