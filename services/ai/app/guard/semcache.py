"""Semantic answer cache on Postgres ``ta_semcache`` (D16, D33, 06-ai.md §4).

Used (looked up and stored) only when all hold:
- the question is about an experiment (``experiment_slug`` set),
- it is the first question of its conversation (later answers depend on the history),
- ``simulator_state`` is null, or its ``config`` equals ``experiments.config`` (JSON value
  equality, key order ignored) and ``t`` / ``step`` are absent or 0 — then the screen is
  fully determined by the default config and one answer fits everyone.

Such a shared answer is generated from the server's view of the screen
(:func:`default_screen`), never from the client's ``simulator_state``: extra keys the
client sends (``running``, ``ready_queue``…, or anything an attacker writes) do not reach
the prompt, so they cannot shape an answer that is then served to other users.

An entry is stored only for a complete, grounded answer (sources not empty, not cut at the
output cap).

A hit needs the same experiment, the same hint level, the same ``embed_model`` (a model
change misses everything), an unexpired row (7 days), a row newer than the experiment's
last change (``created_at >= experiments.updated_at``: content edits invalidate), and
cosine similarity ≥ 0.95 between the question embeddings.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models.ai import TaSemcache
from campus_common.models.campus import Experiment
from campus_common.time import utc_now

SEMCACHE_TTL = timedelta(days=7)
SIMILARITY_THRESHOLD = 0.95
_PROGRESS_KEYS = ("t", "step")


@dataclass(frozen=True, slots=True)
class CachedAnswer:
    id: int
    answer: str
    sources: list[dict[str, Any]]
    similarity: float


def normalize_question(text: str) -> str:
    """Whitespace-collapsed question: the text that is embedded and stored."""
    return " ".join(text.split())


def _at_start(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == 0


def default_screen(
    simulator_state: Mapping[str, Any] | None, type_key: str, default_config: Mapping[str, Any]
) -> dict[str, Any] | None:
    """The screen a cacheable request stands for: none, or the default screen at ``t`` 0."""
    if simulator_state is None:
        return None
    return {"type": type_key, "config": dict(default_config), "t": 0}


def is_cache_eligible(
    *,
    has_experiment: bool,
    first_question: bool,
    simulator_state: Mapping[str, Any] | None,
    default_config: Mapping[str, Any] | None,
) -> bool:
    if not has_experiment or not first_question:
        return False
    if simulator_state is None:
        return True
    if "config" not in simulator_state or simulator_state["config"] != default_config:
        return False
    return all(
        key not in simulator_state or _at_start(simulator_state[key]) for key in _PROGRESS_KEYS
    )


async def lookup(
    session: AsyncSession,
    *,
    experiment_id: int,
    hint_level: int,
    embed_model: str,
    vector: Sequence[float],
) -> CachedAnswer | None:
    # Filtered HNSW scans must keep looking past filtered-out rows (transaction-local).
    await session.execute(select(func.set_config("hnsw.iterative_scan", "relaxed_order", True)))
    distance = TaSemcache.question_embedding.cosine_distance(list(vector)).label("distance")
    stmt = (
        select(TaSemcache.id, TaSemcache.answer, TaSemcache.sources, distance)
        .join(Experiment, Experiment.id == TaSemcache.experiment_id)
        .where(
            TaSemcache.experiment_id == experiment_id,
            TaSemcache.hint_level == hint_level,
            TaSemcache.embed_model == embed_model,
            TaSemcache.expires_at > func.now(),
            TaSemcache.created_at >= Experiment.updated_at,
        )
        .order_by(distance, TaSemcache.id)
        .limit(1)
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return None
    similarity = 1.0 - float(row.distance)
    if similarity < SIMILARITY_THRESHOLD:
        return None
    await session.execute(
        update(TaSemcache).where(TaSemcache.id == row.id).values(hit_count=TaSemcache.hit_count + 1)
    )
    # JSONB does not keep key order: rebuild in the SSE contract's order.
    sources = [
        {"experiment_slug": s.get("experiment_slug"), "heading": s.get("heading")}
        for s in row.sources
        if isinstance(s, dict)
    ]
    return CachedAnswer(id=row.id, answer=row.answer, sources=sources, similarity=similarity)


async def store(
    session: AsyncSession,
    *,
    experiment_id: int,
    hint_level: int,
    question: str,
    vector: Sequence[float],
    answer: str,
    sources: list[dict[str, Any]],
    embed_model: str,
) -> None:
    await session.execute(
        insert(TaSemcache).values(
            experiment_id=experiment_id,
            hint_level=hint_level,
            question=question,
            question_embedding=list(vector),
            answer=answer,
            sources=sources,
            embed_model=embed_model,
            expires_at=utc_now() + SEMCACHE_TTL,
        )
    )
