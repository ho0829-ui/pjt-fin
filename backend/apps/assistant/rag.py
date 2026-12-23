"""Hybrid RAG search (pgvector cosine + pg_trgm + RRF) shared by TA and Library (D33, D43, D57)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from django.conf import settings
from django.db import connection, models, transaction
from django.db.models import F, FloatField, Func, Lookup, Q, QuerySet, Value
from pgvector.django import CosineDistance

from apps.assistant import guards, proxy
from apps.assistant.models import EMBEDDING_DIMENSIONS, RagChunk
from apps.common.exceptions import ApiError, ErrorCode, ServiceUnavailable, ValidationFailed
from apps.labs.models import Experiment, ExperimentStatus

logger = logging.getLogger(__name__)

RRF_K = 60
BRANCH_TOP_K = 20
# The focus list has no relevance cut-off in hybrid mode, so a longer list would let the current
# experiment fill all top results even when the question is about another experiment.
FOCUS_TOP_K = 3
TRGM_WORD_SIMILARITY_THRESHOLD = 0.2
DEFAULT_SEARCH_LIMIT = 5
MAX_SEARCH_LIMIT = 20


class _WordSimilarity(Func):
    function = "word_similarity"
    output_field = FloatField()


class _WordSimilarLookup(Lookup):
    """PostgreSQL pg_trgm `<%` operator (`query <% content`) using GIN `gin_trgm_ops` index."""

    lookup_name = "word_similar"

    def as_sql(self, compiler: Any, conn: Any) -> tuple[str, list[Any]]:
        lhs, lhs_params = self.process_lhs(compiler, conn)
        rhs, rhs_params = self.process_rhs(compiler, conn)
        return f"{rhs} <%% {lhs}", [*rhs_params, *lhs_params]


models.TextField.register_lookup(_WordSimilarLookup)


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: int
    experiment_id: int | None
    experiment_slug: str | None
    experiment_title: str | None
    concept_id: int | None
    concept_slug: str | None
    building_slug: str | None
    heading: str
    content: str
    source_url: str | None
    license: str | None
    score: float


@dataclass(frozen=True, slots=True)
class SearchResult:
    hits: list[SearchHit]
    mode: Literal["hybrid", "keyword"]
    embed_model: str | None
    query_embedding: list[float] | None
    query_embed_tokens: int
    budget_exceeded: bool


def _scoped_queryset(
    *,
    building_slug: str | None,
    include_concepts: bool,
) -> QuerySet[RagChunk]:
    exp_q = Q(experiment__isnull=False, experiment__status=ExperimentStatus.PUBLISHED)
    if building_slug is not None:
        exp_q &= Q(experiment__building__slug=building_slug)

    if not include_concepts:
        scope_q = exp_q
    else:
        concept_q = Q(experiment__isnull=True)
        if building_slug is not None:
            concept_q &= Q(concept__building__slug=building_slug)
        scope_q = exp_q | concept_q

    return (
        RagChunk.objects.select_related(
            "experiment",
            "experiment__building",
            "concept",
            "concept__building",
        )
        .filter(scope_q)
        .defer("embedding")
    )


def _resolve_scope(
    *,
    building_slug: str | None,
    experiment_slug: str | None,
) -> tuple[str | None, int | None]:
    """Return ``(building_slug, focus_experiment_id)`` for the search scope.

    The focus experiment is the published experiment named by ``experiment_slug`` (the TA's
    current experiment); its chunks get an extra RRF list so they reach the top results more
    easily. Without an experiment context there is no focus list and ranking is unchanged.
    """
    if experiment_slug is None:
        return building_slug, None
    exp = (
        Experiment.objects.select_related("building")
        .filter(slug=experiment_slug, status=ExperimentStatus.PUBLISHED)
        .only("id", "building__slug")
        .first()
    )
    if exp is None:
        return building_slug, None
    return (building_slug if building_slug is not None else exp.building.slug), exp.id


def _to_hit(chunk: RagChunk, score: float) -> SearchHit:
    exp = chunk.experiment
    concept = chunk.concept
    if exp is not None:
        bldg_slug = exp.building.slug if exp.building_id else None
    elif concept is not None and concept.building_id:
        bldg_slug = concept.building.slug
    else:
        bldg_slug = None

    return SearchHit(
        chunk_id=chunk.id,
        experiment_id=chunk.experiment_id,
        experiment_slug=exp.slug if exp is not None else None,
        experiment_title=exp.title if exp is not None else None,
        concept_id=chunk.concept_id,
        concept_slug=concept.slug if concept is not None else None,
        building_slug=bldg_slug,
        heading=chunk.heading,
        content=chunk.content,
        source_url=chunk.source_url,
        license=chunk.license,
        score=score,
    )


def search(
    query: str,
    *,
    building_slug: str | None = None,
    experiment_slug: str | None = None,
    include_concepts: bool = False,
    limit: int = DEFAULT_SEARCH_LIMIT,
    query_embedding: list[float] | None = None,
    embed_model: str | None = None,
    allow_embed: bool = True,
    transport: httpx.BaseTransport | None = None,
) -> SearchResult:
    """Run hybrid (pgvector + pg_trgm + RRF) or keyword-only search over `rag_chunks`.

    - TA RAG passes `include_concepts=False` (published experiment chunks only).
    - With `experiment_slug` (TA's current experiment), that experiment's best `FOCUS_TOP_K`
      chunks form a third RRF list (same k) on top of the vector and trigram lists, so they
      reach the top `limit` more easily. Without it the result is the plain two-list RRF.
    - Library search passes `include_concepts=True` (published experiments + collected concepts).
    - Falls back to `mode="keyword"` (trigram only) in mock mode, on embedding failure, or
      when the global daily AI budget is exceeded.
    """
    clean_query = " ".join((query or "").strip().split())
    capped_limit = max(1, min(int(limit), MAX_SEARCH_LIMIT))
    if not clean_query:
        return SearchResult(
            hits=[],
            mode="keyword",
            embed_model=embed_model,
            query_embedding=query_embedding,
            query_embed_tokens=0,
            budget_exceeded=False,
        )

    resolved_building, focus_experiment_id = _resolve_scope(
        building_slug=building_slug,
        experiment_slug=experiment_slug,
    )

    resolved_embedding = query_embedding
    resolved_model = embed_model
    embed_tokens = 0
    budget_exceeded = False
    is_mock_mode = str(getattr(settings, "LLM_MODE", "mock")) == "mock"
    expected_dim = EMBEDDING_DIMENSIONS

    if is_mock_mode:
        mode: Literal["hybrid", "keyword"] = "keyword"
    elif resolved_embedding is not None and resolved_model and resolved_model != "mock":
        mode = "hybrid"
    elif resolved_embedding is None:
        if not allow_embed:
            mode = "keyword"
        elif guards.is_budget_exceeded():
            budget_exceeded = True
            mode = "keyword"
        else:
            try:
                emb_resp = proxy.embed([clean_query], purpose="query", transport=transport)
                vectors = emb_resp.get("vectors")
                model_name = str(emb_resp.get("model") or "").strip()
                embed_tokens = max(0, int(emb_resp.get("tokens") or 0))
                if (
                    isinstance(vectors, list)
                    and len(vectors) == 1
                    and isinstance(vectors[0], list)
                    and len(vectors[0]) == expected_dim
                    and model_name
                    and model_name != "mock"
                ):
                    resolved_embedding = vectors[0]
                    resolved_model = model_name
                    mode = "hybrid"
                else:
                    mode = "keyword"
            except ApiError as exc:
                if exc.code == ErrorCode.AI_BUDGET_EXCEEDED:
                    budget_exceeded = True
                    mode = "keyword"
                elif isinstance(exc, (ServiceUnavailable, ValidationFailed)):
                    logger.warning(
                        "RAG query embedding failed (code=%s); falling back to keyword search",
                        exc.code.value,
                    )
                    mode = "keyword"
                else:
                    raise
    else:
        mode = "keyword"

    base_qs = _scoped_queryset(
        building_slug=resolved_building,
        include_concepts=include_concepts,
    )

    vector_chunks: list[RagChunk] = []
    trigram_chunks: list[RagChunk] = []
    focus_chunks: list[RagChunk] = []

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SET LOCAL pg_trgm.word_similarity_threshold = %s",
                [TRGM_WORD_SIMILARITY_THRESHOLD],
            )
            if mode == "hybrid":
                cursor.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")

        if mode == "hybrid" and resolved_embedding is not None and resolved_model:
            vector_chunks = list(
                base_qs.filter(embed_model=resolved_model)
                .annotate(distance=CosineDistance("embedding", resolved_embedding))
                .order_by("distance", "id")[:BRANCH_TOP_K]
            )

        trigram_chunks = list(
            base_qs.filter(content__word_similar=clean_query)
            .annotate(trgm_sim=_WordSimilarity(Value(clean_query), F("content")))
            .order_by("-trgm_sim", "id")[:BRANCH_TOP_K]
        )

        if focus_experiment_id is not None:
            # Third RRF list: the current experiment's chunks only, ranked the same way as the
            # main branch of this mode (vector distance when hybrid, trigram otherwise).
            focus_qs = base_qs.filter(experiment_id=focus_experiment_id)
            if mode == "hybrid" and resolved_embedding is not None and resolved_model:
                focus_chunks = list(
                    focus_qs.filter(embed_model=resolved_model)
                    .annotate(distance=CosineDistance("embedding", resolved_embedding))
                    .order_by("distance", "id")[:FOCUS_TOP_K]
                )
            else:
                focus_chunks = list(
                    focus_qs.filter(content__word_similar=clean_query)
                    .annotate(trgm_sim=_WordSimilarity(Value(clean_query), F("content")))
                    .order_by("-trgm_sim", "id")[:FOCUS_TOP_K]
                )

    rrf_scores: dict[int, float] = {}
    chunks_by_id: dict[int, RagChunk] = {}

    for rank, chunk in enumerate(vector_chunks, start=1):
        chunks_by_id[chunk.id] = chunk
        rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)

    for rank, chunk in enumerate(trigram_chunks, start=1):
        chunks_by_id[chunk.id] = chunk
        rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)

    for rank, chunk in enumerate(focus_chunks, start=1):
        chunks_by_id[chunk.id] = chunk
        rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)

    ranked_ids = sorted(
        rrf_scores.keys(),
        key=lambda cid: (-rrf_scores[cid], cid),
    )[:capped_limit]

    hits = [_to_hit(chunks_by_id[cid], rrf_scores[cid]) for cid in ranked_ids]

    return SearchResult(
        hits=hits,
        mode=mode,
        embed_model=resolved_model,
        query_embedding=resolved_embedding,
        query_embed_tokens=embed_tokens,
        budget_exceeded=budget_exceeded,
    )
