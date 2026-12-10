from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class Question(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "questions"

    experiment_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("experiments.id"),
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    choices: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    answer: Mapped[Any] = mapped_column(JSONB, nullable=False)
    hints: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    misconception: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    golden_bell_ok: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
    )

    __table_args__ = (UniqueConstraint("experiment_id", "key", name="uq_questions_experiment_key"),)


class QuestionConcept(TimestampMixin, Base):
    __tablename__ = "question_concepts"

    question_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("questions.id"),
        primary_key=True,
    )
    concept_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("concepts.id"),
        primary_key=True,
    )
