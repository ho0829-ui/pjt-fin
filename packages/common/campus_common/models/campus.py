from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class Building(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "buildings"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    map_slot: Mapped[str] = mapped_column(String(32), nullable=False)
    theme: Mapped[str | None] = mapped_column(String(64), nullable=True)
    module_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class ExperimentType(TimestampMixin, Base):
    __tablename__ = "experiment_types"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    config_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class Experiment(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "experiments"

    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    building_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("buildings.id"), nullable=False)
    type_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("experiment_types.key"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    misconceptions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    )
    is_flagship: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    difficulty: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    # Front matter `sources`: [{title, url, license}] (F-TA-2). RAG chunks join this for
    # attribution instead of copying it per chunk.
    sources: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    )
    content_path: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'draft'"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
