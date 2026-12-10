from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class ExperimentProgress(TimestampMixin, Base):
    __tablename__ = "experiment_progress"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    experiment_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("experiments.id"),
        primary_key=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'not_started'"),
    )
    best_score: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    last_visited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class QuizAttempt(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "quiz_attempts"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id"), nullable=False)
    context: Mapped[str] = mapped_column(String(20), nullable=False)
    answer: Mapped[Any] = mapped_column(JSONB, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hint_level: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index("ix_quiz_attempts_user_created_desc", "user_id", text("created_at DESC")),
        Index("ix_quiz_attempts_question_correct", "question_id", "is_correct"),
    )
