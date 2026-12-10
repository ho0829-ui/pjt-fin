"""Hybrid chunk search: pgvector cosine + pg_trgm, fused by RRF (D33, 06-ai.md §1).

Shared by the TA (``/ta/chat``) and, later, the library search (F-LIB). The module only
touches the DB through SQLAlchemy and ``campus_common.models``: the caller embeds the
question (the AI service through ``llm/client.py``) and passes the vector, or ``None`` in
mock mode (mock vectors carry no meaning, so only the trigram list is used).

1. Scope: published experiments, optionally one building (lab). External chunks
   (``experiment_id IS NULL``) are not searched yet.
2. Vector list: ``embed_model = <current model>``, ``ORDER BY embedding <=> :q LIMIT 20``
   (HNSW cosine). ``hnsw.iterative_scan = relaxed_order`` keeps scanning when the scope
   filter drops candidates, and the result is re-sorted by distance.
3. Trigram list: ``:q <% content`` (``word_similarity`` ≥ threshold, GIN ``gin_trgm_ops``),
   ``ORDER BY word_similarity(:q, content) DESC LIMIT 20``. Not filtered by ``embed_model``:
   trigram does not depend on the vector, so search keeps working while a model change is
   being re-embedded (reconcile swaps one experiment's rows in one transaction).
   Headings are not matched (no index; decided after evals, F-TA-4).
4. RRF: ``score = Σ 1 / (k + rank)`` with k = 60 over the lists a chunk appears in; ties go
   to the better single-list rank, then the lower chunk id. Top 5.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, Text, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models.ai import RagChunk
from campus_common.models.campus import Experiment

RRF_K = 60
CANDIDATES_PER_LIST = 20
DEFAULT_LIMIT = 5
TRGM_WORD_SIMILARITY_THRESHOLD = 0.2
QUERY_TEXT_MAX_CHARS = 500
PUBLISHED = "published"


@dataclass(frozen=True, slots=True)
class SearchQuery:
    text: str
    embed_model: str
    vector: Sequence[float] | None = None
    building_id: int | None = None
    limit: int = DEFAULT_LIMIT


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: int
    experiment_id: int
    experiment_slug: str
    experiment_title: str
    heading: str
    content: str
    score: float
    vector_rank: int | None
    trgm_rank: int | None


@dataclass(frozen=True, slots=True)
class FusedId:
    id: int
    score: float
    ranks: tuple[int | None, ...]


@dataclass(frozen=True, slots=True)
class _Row:
    id: int
    experiment_id: int
    heading: str
    content: str


def rrf_fuse(
    rankings: Sequence[Sequence[int]],
    *,
    k: int = RRF_K,
    limit: int = DEFAULT_LIMIT,
) -> list[FusedId]:
    """Reciprocal rank fusion of id lists (each best-first, ranks start at 1)."""
    ranks: dict[int, list[int | None]] = {}
    for list_index, ranking in enumerate(rankings):
        for position, item in enumerate(ranking, start=1):
            slot = ranks.setdefault(item, [None] * len(rankings))
            if slot[list_index] is None:
                slot[list_index] = position
    fused = [
        FusedId(
            id=item,
            score=sum(1.0 / (k + r) for r in item_ranks if r is not None),
            ranks=tuple(item_ranks),
        )
        for item, item_ranks in ranks.items()
    ]
    fused.sort(
        key=lambda f: (-f.score, min(r for r in f.ranks if r is not None), f.id),
    )
    return fused[:limit]


async def _scope(session: AsyncSession, building_id: int | None) -> dict[int, tuple[str, str]]:
    stmt = select(Experiment.id, Experiment.slug, Experiment.title).where(
        Experiment.status == PUBLISHED
    )
    if building_id is not None:
        stmt = stmt.where(Experiment.building_id == building_id)
    return {row.id: (row.slug, row.title) for row in await session.execute(stmt)}


def vector_statement(
    experiment_ids: Sequence[int], embed_model: str, vector: Sequence[float]
) -> Select[Any]:
    distance = RagChunk.embedding.cosine_distance(list(vector)).label("distance")
    return (
        select(
            RagChunk.id,
            RagChunk.experiment_id,
            RagChunk.heading,
            RagChunk.content,
            distance,
        )
        .where(RagChunk.embed_model == embed_model, RagChunk.experiment_id.in_(experiment_ids))
        .order_by(distance)
        .limit(CANDIDATES_PER_LIST)
    )


def trigram_statement(experiment_ids: Sequence[int], text: str) -> Select[Any]:
    similarity = func.word_similarity(text, RagChunk.content).label("similarity")
    return (
        select(
            RagChunk.id,
            RagChunk.experiment_id,
            RagChunk.heading,
            RagChunk.content,
            similarity,
        )
        .where(
            RagChunk.experiment_id.in_(experiment_ids),
            literal(text, Text()).op("<%")(RagChunk.content),
        )
        .order_by(similarity.desc(), RagChunk.id)
        .limit(CANDIDATES_PER_LIST)
    )


async def set_search_settings(session: AsyncSession) -> None:
    """Transaction-local planner/extension settings for the two queries."""
    await session.execute(
        select(
            func.set_config(
                "pg_trgm.word_similarity_threshold", str(TRGM_WORD_SIMILARITY_THRESHOLD), True
            ),
            func.set_config("hnsw.iterative_scan", "relaxed_order", True),
        )
    )


async def search_chunks(session: AsyncSession, query: SearchQuery) -> list[SearchHit]:
    """Top ``query.limit`` chunks for ``query`` (see module docstring for the rules)."""
    scope = await _scope(session, query.building_id)
    if not scope:
        return []
    ids = list(scope)
    text = " ".join(query.text.split())[:QUERY_TEXT_MAX_CHARS]
    await set_search_settings(session)

    rows: dict[int, _Row] = {}
    vector_ids: list[int] = []
    if query.vector is not None:
        result = await session.execute(vector_statement(ids, query.embed_model, query.vector))
        # relaxed_order may return slightly out-of-order rows: re-sort by distance.
        for row in sorted(result, key=lambda r: (r.distance, r.id)):
            rows[row.id] = _Row(row.id, row.experiment_id, row.heading, row.content)
            vector_ids.append(row.id)

    trgm_ids: list[int] = []
    if text:
        for row in await session.execute(trigram_statement(ids, text)):
            rows[row.id] = _Row(row.id, row.experiment_id, row.heading, row.content)
            trgm_ids.append(row.id)

    hits: list[SearchHit] = []
    for fused in rrf_fuse([vector_ids, trgm_ids], limit=query.limit):
        row = rows[fused.id]
        slug, title = scope[row.experiment_id]
        hits.append(
            SearchHit(
                chunk_id=row.id,
                experiment_id=row.experiment_id,
                experiment_slug=slug,
                experiment_title=title,
                heading=row.heading,
                content=row.content,
                score=fused.score,
                vector_rank=fused.ranks[0],
                trgm_rank=fused.ranks[1],
            )
        )
    return hits
