"""``POST /internal/search`` — hybrid chunk search for the library (Core → AI, F-LIB, D44(12)).

Protected by ``X-Internal-Token`` like every ``/internal/*`` route. Same search module as the
TA (``app/rag/search.py``, D43): scope = published experiments (one building when
``building_slug`` is given; an unknown slug is an empty result), vector top 20 + trigram
top 20 → RRF k=60 → top ``limit``.

Mode (D45 M6):
- ``hybrid`` only when the live model embedded the query: the embedding tokens are
  reserved in the global daily budget ``ai:budget:{date}`` up front (the TA's
  :func:`app.guard.quota.reserve_budget`) and settled to the real count afterwards.
- ``keyword`` (trigram only, not an error) in mock mode, when the budget is used up, or when
  the embedding fails (connection, timeout, 5xx, wrong dimension, missing live settings,
  Redis unavailable for the budget). A failed embedding refunds its reservation, and so
  does a cancelled request (Core gave up): settling the budget and closing the client run
  shielded from cancellation, bounded by :data:`CLEANUP_TIMEOUT_SEC`.
- An unknown ``building_slug`` is an empty ``keyword`` result without an embedding.

DB errors are 503 ``AI_UNAVAILABLE``. The query text is never logged (lengths only).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.guard import quota
from app.llm.client import LLMClient, estimate_tokens, get_llm_client
from app.rag.search import QUERY_TEXT_MAX_CHARS, SearchHit, SearchQuery, search_chunks
from campus_common.auth import require_internal_token
from campus_common.config import Settings, get_settings
from campus_common.db import get_session
from campus_common.errors import AppError, ErrorCode
from campus_common.models.campus import Building, Experiment
from campus_common.redis import get_redis

logger = logging.getLogger(__name__)

SEARCH_MAX_LIMIT = 20
SEARCH_DEFAULT_LIMIT = 10
# Core waits ~5 s for the whole call; the live client's own timeout is 30 s (+1 retry), so
# the query embedding gets a tighter bound here and falls back to trigram when it is slow.
EMBED_TIMEOUT_SEC = 2.5
# Shielded cleanup (budget settlement, client close) still ends within this bound.
CLEANUP_TIMEOUT_SEC = 5.0
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
UNAVAILABLE_MESSAGE = "지금 검색을 할 수 없어요. 잠시 후 다시 시도해 주세요."

SearchMode = Literal["hybrid", "keyword"]

router = APIRouter(
    prefix="/internal",
    tags=["internal"],
    dependencies=[Depends(require_internal_token)],
)


class ChunkSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(min_length=1, max_length=QUERY_TEXT_MAX_CHARS)]
    building_slug: Annotated[str, StringConstraints(pattern=SLUG_PATTERN, max_length=64)] | None = (
        None
    )
    limit: int = Field(default=SEARCH_DEFAULT_LIMIT, ge=1, le=SEARCH_MAX_LIMIT)


class ChunkSearchHit(BaseModel):
    chunk_id: int
    experiment_slug: str
    experiment_title: str
    building_slug: str
    heading: str
    content: str
    score: float


class ChunkSearchResult(BaseModel):
    mode: SearchMode
    embed_model: str
    hits: list[ChunkSearchHit]


class ChunkSearchResponse(BaseModel):
    data: ChunkSearchResult


def _unavailable() -> AppError:
    return AppError(ErrorCode.AI_UNAVAILABLE, 503, UNAVAILABLE_MESSAGE)


def _normalize(text: str) -> str:
    return " ".join(text.split())[:QUERY_TEXT_MAX_CHARS]


async def _building_id(session: AsyncSession, slug: str) -> int | None:
    return (
        await session.execute(select(Building.id).where(Building.slug == slug))
    ).scalar_one_or_none()


async def _building_slugs(session: AsyncSession, experiment_ids: Sequence[int]) -> dict[int, str]:
    if not experiment_ids:
        return {}
    rows = await session.execute(
        select(Experiment.id, Building.slug)
        .join(Building, Building.id == Experiment.building_id)
        .where(Experiment.id.in_(set(experiment_ids)))
    )
    return {row.id: row.slug for row in rows}


async def _embed_query(
    settings: Settings, text: str
) -> tuple[list[float] | None, str, int, str | None]:
    """Embed ``text`` for the vector list. -> (vector, embed_model, tokens, fallback reason).

    ``vector`` is ``None`` (keyword mode) in mock mode, when the budget is used up or when
    the embedding cannot be made; ``reason`` says why (for the log).
    """
    try:
        client: LLMClient = get_llm_client(settings)
    except AppError:
        # Missing live settings (logged by LLMConfigError without values).
        return None, settings.embed_model or "unknown", 0, "config"
    try:
        if client.mode == "mock":
            return None, client.embed_model, 0, "mock"
        try:
            reservation = await quota.reserve_budget(
                get_redis(), settings, estimate_tokens(text), quota.today()
            )
        except RedisError:
            logger.warning("library search: budget unavailable (redis); keyword only")
            return None, client.embed_model, 0, "budget_unavailable"
        if reservation is None:
            return None, client.embed_model, 0, "budget_exceeded"
        tokens = 0
        vector: list[float] | None = None
        reason: str | None = None
        try:
            async with asyncio.timeout(EMBED_TIMEOUT_SEC):
                embedded = await client.embed([text])
            vector, tokens = embedded.vectors[0], embedded.tokens
        except (AppError, TimeoutError) as exc:
            reason = "embed_timeout" if isinstance(exc, TimeoutError) else "embed_failed"
            logger.warning("library search: query embedding failed (%s); keyword only", reason)
        finally:
            # Also when the request is cancelled mid-embedding: give the reservation back.
            with anyio.move_on_after(CLEANUP_TIMEOUT_SEC, shield=True):
                try:
                    await quota.settle_budget(get_redis(), reservation, tokens)
                except (RedisError, OSError):
                    logger.warning("library search: budget settlement failed (redis)")
        return vector, client.embed_model, tokens, reason
    finally:
        with anyio.move_on_after(CLEANUP_TIMEOUT_SEC, shield=True):
            await client.aclose()


def _hits(found: Sequence[SearchHit], buildings: dict[int, str]) -> list[ChunkSearchHit]:
    return [
        ChunkSearchHit(
            chunk_id=hit.chunk_id,
            experiment_slug=hit.experiment_slug,
            experiment_title=hit.experiment_title,
            building_slug=buildings.get(hit.experiment_id, ""),
            heading=hit.heading,
            content=hit.content,
            score=hit.score,
        )
        for hit in found
    ]


@router.post("/search", response_model=ChunkSearchResponse)
async def search(
    body: ChunkSearchRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ChunkSearchResponse:
    settings = get_settings()
    started = time.perf_counter()
    text = _normalize(body.text)
    if not text:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            400,
            "입력값을 확인해 주세요.",
            details={
                "errors": [
                    {"loc": ["body", "text"], "msg": "검색어가 비어 있어요", "type": "empty"}
                ]
            },
        )

    building_id: int | None = None
    try:
        if body.building_slug is not None:
            building_id = await _building_id(session, body.building_slug)
        # End the read transaction before the embedding (an outside HTTP call).
        await session.commit()
    except (SQLAlchemyError, OSError) as exc:
        logger.error("library search: DB lookup failed (%s)", type(exc).__name__)
        raise _unavailable() from None

    if body.building_slug is not None and building_id is None:
        # Unknown building: empty result, no embedding spent (so no vector list: keyword).
        embed_model = "mock" if settings.llm_mode == "mock" else settings.embed_model or "unknown"
        return ChunkSearchResponse(
            data=ChunkSearchResult(mode="keyword", embed_model=embed_model, hits=[])
        )

    vector, embed_model, tokens, reason = await _embed_query(settings, text)
    mode = "hybrid" if vector is not None else "keyword"
    try:
        found = await search_chunks(
            session,
            SearchQuery(
                text=text,
                embed_model=embed_model,
                vector=vector,
                building_id=building_id,
                limit=body.limit,
            ),
        )
        buildings = (
            {hit.experiment_id: body.building_slug for hit in found}
            if body.building_slug is not None
            else await _building_slugs(session, [hit.experiment_id for hit in found])
        )
        await session.commit()
    except (SQLAlchemyError, OSError) as exc:
        logger.error("library search: DB search failed (%s)", type(exc).__name__)
        raise _unavailable() from None

    logger.info(
        "internal search mode=%s fallback=%s hits=%d limit=%d chars=%d building=%s "
        "tokens=%d latency_ms=%d",
        mode,
        reason or "-",
        len(found),
        body.limit,
        len(text),
        body.building_slug or "-",
        tokens,
        round((time.perf_counter() - started) * 1000),
    )
    return ChunkSearchResponse(
        data=ChunkSearchResult(mode=mode, embed_model=embed_model, hits=_hits(found, buildings))
    )
