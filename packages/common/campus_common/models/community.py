from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class Post(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "posts"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PostTag(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "post_tags"

    post_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("posts.id"), nullable=False)
    concept_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("concepts.id"),
        nullable=True,
    )
    experiment_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("experiments.id"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "(concept_id IS NOT NULL AND experiment_id IS NULL) OR "
            "(concept_id IS NULL AND experiment_id IS NOT NULL)",
            name="concept_or_experiment",
        ),
    )


class Comment(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "comments"

    post_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("posts.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("comments.id"),
        nullable=True,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PostLike(TimestampMixin, Base):
    __tablename__ = "post_likes"

    post_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("posts.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)


class ConferenceSubmission(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "conference_submissions"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    abstract: Mapped[str] = mapped_column(Text, nullable=False)
    type_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("experiment_types.key"),
        nullable=False,
    )
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'draft'"),
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    post_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("posts.id"), nullable=True)
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
