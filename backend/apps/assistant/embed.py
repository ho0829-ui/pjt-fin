"""RAG chunk reconciliation and batched embedding via ai-proxy (06-ai.md §1, D41, D57)."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import httpx
from django.conf import settings
from django.db import connection, transaction

from apps.assistant import proxy
from apps.assistant.chunking import (
    MAX_EMBED_TEXT_CHARS,
    ChunkDraft,
    chunk_collected_concept,
    chunk_experiment,
)
from apps.assistant.models import RagChunk
from apps.common.exceptions import ErrorCode, ServiceUnavailable
from apps.labs.models import Concept, ConceptOrigin, ConceptSource, Experiment, ExperimentStatus

logger = logging.getLogger(__name__)

EMBED_ADVISORY_LOCK_KEY = 0x454D4244  # "EMBD" — global single-runner lock
EMBED_EXP_LOCK_NAMESPACE = 0x45585043  # "EXPC" — per-experiment write lock

BATCH_MAX_TEXTS = 64
BATCH_MAX_TEXT_CHARS = MAX_EMBED_TEXT_CHARS  # 4,000
BATCH_MAX_TOTAL_CHARS = 100_000


@dataclass(slots=True)
class EmbedReport:
    embed_model: str = ""
    embed_dim: int = 0
    dry_run: bool = False
    only: str | None = None
    all_rebuild: bool = False
    skipped_locked: bool = False
    experiments_checked: int = 0
    concepts_checked: int = 0
    chunks_kept: int = 0
    chunks_created: int = 0
    chunks_deleted: int = 0
    batches: int = 0
    tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "embed_model": self.embed_model,
            "embed_dim": self.embed_dim,
            "dry_run": self.dry_run,
            "only": self.only,
            "all_rebuild": self.all_rebuild,
            "skipped_locked": self.skipped_locked,
            "experiments_checked": self.experiments_checked,
            "concepts_checked": self.concepts_checked,
            "chunks_kept": self.chunks_kept,
            "chunks_created": self.chunks_created,
            "chunks_deleted": self.chunks_deleted,
            "batches": self.batches,
            "tokens": self.tokens,
        }


@dataclass(slots=True)
class _ExperimentPlan:
    experiment: Experiment
    stale_ids: list[int]
    missing_drafts: list[ChunkDraft]
    kept_count: int


@dataclass(slots=True)
class _ConceptPlan:
    concept: Concept | None
    stale_ids: list[int]
    missing_drafts: list[tuple[Concept, ChunkDraft]]
    kept_count: int


def _build_batches(texts: list[str]) -> list[list[str]]:
    """Split texts into batches respecting ai-proxy limits (64 items, 4k each, 100k total)."""
    batches: list[list[str]] = []
    current: list[str] = []
    current_chars = 0

    for raw in texts:
        text = raw[:BATCH_MAX_TEXT_CHARS]
        text_len = len(text)
        if current and (
            len(current) >= BATCH_MAX_TEXTS or current_chars + text_len > BATCH_MAX_TOTAL_CHARS
        ):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(text)
        current_chars += text_len

    if current:
        batches.append(current)
    return batches


def _embed_all_texts(
    texts: list[str],
    *,
    expected_dim: int,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[list[float]], int, int]:
    """Call `proxy.embed(..., purpose='content')` in batches outside any DB transaction."""
    if not texts:
        return [], 0, 0
    batches = _build_batches(texts)
    vectors: list[list[float]] = []
    total_tokens = 0
    for batch in batches:
        resp = proxy.embed(batch, purpose="content", transport=transport)
        batch_vectors = resp.get("vectors")
        if not isinstance(batch_vectors, list) or len(batch_vectors) != len(batch):
            raise ServiceUnavailable(
                code=ErrorCode.AI_UNAVAILABLE,
                message="임베딩 응답 벡터 개수가 일치하지 않아요.",
                details={"reason": "upstream_error"},
            )
        for vec in batch_vectors:
            if not isinstance(vec, list) or len(vec) != expected_dim:
                raise ServiceUnavailable(
                    code=ErrorCode.AI_UNAVAILABLE,
                    message="임베딩 차원이 일치하지 않아요.",
                    details={
                        "reason": "dimension_mismatch",
                        "expected_dimensions": expected_dim,
                        "actual_dimensions": len(vec) if isinstance(vec, list) else 0,
                    },
                )
            vectors.append(vec)
        total_tokens += max(0, int(resp.get("tokens") or 0))
    return vectors, len(batches), total_tokens


def _plan_experiment(
    exp: Experiment,
    existing_rows: list[RagChunk],
    *,
    embed_model: str,
    all_rebuild: bool,
) -> _ExperimentPlan:
    drafts = chunk_experiment(exp.title, exp.content)
    if all_rebuild:
        return _ExperimentPlan(
            experiment=exp,
            stale_ids=[row.id for row in existing_rows],
            missing_drafts=drafts,
            kept_count=0,
        )

    # Match existing (content_hash, embed_model) as a multiset so identical chunks stay intact.
    available_by_hash: dict[str, list[RagChunk]] = defaultdict(list)
    stale_ids: list[int] = []
    for row in existing_rows:
        if row.embed_model == embed_model:
            available_by_hash[row.content_hash].append(row)
        else:
            stale_ids.append(row.id)

    missing_drafts: list[ChunkDraft] = []
    kept_count = 0
    for draft in drafts:
        bucket = available_by_hash.get(draft.content_hash)
        if bucket:
            bucket.pop()
            kept_count += 1
        else:
            missing_drafts.append(draft)

    for leftovers in available_by_hash.values():
        for row in leftovers:
            stale_ids.append(row.id)

    return _ExperimentPlan(
        experiment=exp,
        stale_ids=stale_ids,
        missing_drafts=missing_drafts,
        kept_count=kept_count,
    )


def _plan_concepts(
    concepts: list[Concept],
    existing_concept_chunks: list[RagChunk],
    *,
    embed_model: str,
    all_rebuild: bool,
) -> _ConceptPlan:
    primary_sources: dict[int, ConceptSource] = {}
    concept_ids = [c.id for c in concepts]
    if concept_ids:
        for src in ConceptSource.objects.filter(concept_id__in=concept_ids).order_by(
            "concept_id", "id"
        ):
            if src.concept_id not in primary_sources:
                primary_sources[src.concept_id] = src

    desired_by_concept: dict[int, tuple[Concept, ChunkDraft]] = {}
    for concept in concepts:
        draft = chunk_collected_concept(concept, primary_sources.get(concept.id))
        if draft is not None:
            desired_by_concept[concept.id] = (concept, draft)

    if all_rebuild:
        return _ConceptPlan(
            concept=None,
            stale_ids=[row.id for row in existing_concept_chunks],
            missing_drafts=list(desired_by_concept.values()),
            kept_count=0,
        )

    existing_by_concept: dict[int | None, list[RagChunk]] = defaultdict(list)
    for row in existing_concept_chunks:
        existing_by_concept[row.concept_id].append(row)

    stale_ids: list[int] = []
    missing_drafts: list[tuple[Concept, ChunkDraft]] = []
    kept_count = 0

    for cid, rows in existing_by_concept.items():
        if cid is None or cid not in desired_by_concept:
            stale_ids.extend(row.id for row in rows)
            continue
        _concept, draft = desired_by_concept[cid]
        matched = False
        for row in rows:
            if (
                not matched
                and row.embed_model == embed_model
                and row.content_hash == draft.content_hash
            ):
                matched = True
                kept_count += 1
            else:
                stale_ids.append(row.id)
        if not matched:
            missing_drafts.append(desired_by_concept[cid])

    for cid, pair in desired_by_concept.items():
        if cid not in existing_by_concept:
            missing_drafts.append(pair)

    return _ConceptPlan(
        concept=None,
        stale_ids=stale_ids,
        missing_drafts=missing_drafts,
        kept_count=kept_count,
    )


def reconcile_rag_chunks(
    *,
    only: str | None = None,
    all_rebuild: bool = False,
    dry_run: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> EmbedReport:
    """Reconcile `rag_chunks` for published experiments and `collected` concepts (D41, D57).

    - Guarded by a PostgreSQL session advisory lock (`pg_try_advisory_lock`) so only one
      reconciliation runs at a time.
    - Embedding requests run OUTSIDE any DB transaction/lock.
    - DB writes run in short per-experiment transactions (`FOR SHARE` + per-experiment xact lock).
    """
    report = EmbedReport(dry_run=dry_run, only=only, all_rebuild=all_rebuild)

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [EMBED_ADVISORY_LOCK_KEY])
        row = cursor.fetchone()
        acquired = bool(row and row[0])

    if not acquired:
        logger.info("Skipping RAG chunk reconciliation because another run holds the lock")
        report.skipped_locked = True
        return report

    try:
        model_info = proxy.get_embed_model(transport=transport)
        embed_model = str(model_info.get("model") or "").strip()
        embed_dim = int(model_info.get("dim") or 0)
        expected_dim = int(getattr(settings, "EMBED_DIM", 1536))
        if not embed_model:
            raise ServiceUnavailable(
                code=ErrorCode.AI_UNAVAILABLE,
                message="임베딩 모델 정보를 확인할 수 없어요.",
                details={"reason": "config_missing"},
            )
        if embed_dim != expected_dim:
            raise ServiceUnavailable(
                code=ErrorCode.AI_UNAVAILABLE,
                message="임베딩 차원이 DB 컬럼 차원과 일치하지 않아요.",
                details={
                    "reason": "dimension_mismatch",
                    "expected_dimensions": expected_dim,
                    "actual_dimensions": embed_dim,
                },
            )
        report.embed_model = embed_model
        report.embed_dim = embed_dim

        # 1. Load target published & draft experiments (read-only, outside write tx)
        exp_qs = Experiment.objects.select_related("building").order_by("id")
        if only is not None:
            exp_qs = exp_qs.filter(building__slug=only)
        all_exps = list(exp_qs)
        published_exps = [e for e in all_exps if e.status == ExperimentStatus.PUBLISHED]
        draft_exp_ids = [e.id for e in all_exps if e.status != ExperimentStatus.PUBLISHED]
        report.experiments_checked = len(published_exps)

        pub_ids = [e.id for e in published_exps]
        existing_by_exp: dict[int, list[RagChunk]] = defaultdict(list)
        if pub_ids:
            for chunk in RagChunk.objects.filter(experiment_id__in=pub_ids).only(
                "id", "experiment_id", "content_hash", "embed_model"
            ):
                if chunk.experiment_id is not None:
                    existing_by_exp[chunk.experiment_id].append(chunk)

        exp_plans: list[_ExperimentPlan] = []
        for exp in published_exps:
            plan = _plan_experiment(
                exp,
                existing_by_exp.get(exp.id, []),
                embed_model=embed_model,
                all_rebuild=all_rebuild,
            )
            exp_plans.append(plan)
            report.chunks_kept += plan.kept_count

        draft_chunk_ids: list[int] = []
        if draft_exp_ids:
            draft_chunk_ids = list(
                RagChunk.objects.filter(experiment_id__in=draft_exp_ids).values_list(
                    "id", flat=True
                )
            )

        # 2. Load collected concepts in scope
        concept_qs = Concept.objects.filter(origin=ConceptOrigin.COLLECTED).order_by("id")
        if only is not None:
            concept_qs = concept_qs.filter(building__slug=only)
        collected_concepts = list(concept_qs)
        report.concepts_checked = len(collected_concepts)

        existing_concept_qs = RagChunk.objects.filter(experiment_id__isnull=True).only(
            "id", "concept_id", "content_hash", "embed_model"
        )
        if only is not None:
            existing_concept_qs = existing_concept_qs.filter(concept__building__slug=only)
        concept_plan = _plan_concepts(
            collected_concepts,
            list(existing_concept_qs),
            embed_model=embed_model,
            all_rebuild=all_rebuild,
        )
        report.chunks_kept += concept_plan.kept_count

        # Collect all drafts requiring embedding
        texts_to_embed: list[str] = []
        for plan in exp_plans:
            for draft in plan.missing_drafts:
                texts_to_embed.append(draft.embed_text)
        for _concept, draft in concept_plan.missing_drafts:
            texts_to_embed.append(draft.embed_text)

        planned_deletes = (
            sum(len(p.stale_ids) for p in exp_plans)
            + len(draft_chunk_ids)
            + len(concept_plan.stale_ids)
        )
        if dry_run:
            report.chunks_created = len(texts_to_embed)
            report.chunks_deleted = planned_deletes
            return report

        # 3. Call ai-proxy /internal/embed OUTSIDE any DB transaction
        vectors, batches, tokens = _embed_all_texts(
            texts_to_embed,
            expected_dim=embed_dim,
            transport=transport,
        )
        report.batches = batches
        report.tokens = tokens

        vec_idx = 0

        # 4. Short per-experiment transactions (FOR SHARE + per-experiment advisory lock)
        for plan in exp_plans:
            exp_vectors = vectors[vec_idx : vec_idx + len(plan.missing_drafts)]
            vec_idx += len(plan.missing_drafts)
            if not plan.stale_ids and not plan.missing_drafts:
                continue

            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s, %s)",
                        [EMBED_EXP_LOCK_NAMESPACE, plan.experiment.id],
                    )
                    cursor.execute(
                        "SELECT status FROM labs_experiment WHERE id = %s FOR SHARE",
                        [plan.experiment.id],
                    )
                    status_row = cursor.fetchone()

                if status_row is None or status_row[0] != ExperimentStatus.PUBLISHED:
                    deleted_count, _ = RagChunk.objects.filter(
                        experiment_id=plan.experiment.id
                    ).delete()
                    report.chunks_deleted += deleted_count
                    continue

                if plan.stale_ids:
                    deleted_count, _ = RagChunk.objects.filter(
                        id__in=plan.stale_ids, experiment_id=plan.experiment.id
                    ).delete()
                    report.chunks_deleted += deleted_count

                if plan.missing_drafts:
                    new_rows = [
                        RagChunk(
                            experiment=plan.experiment,
                            concept=None,
                            heading=draft.heading,
                            content=draft.content,
                            embedding=vec,
                            embed_model=embed_model,
                            source_url=None,
                            license=None,
                            content_hash=draft.content_hash,
                        )
                        for draft, vec in zip(plan.missing_drafts, exp_vectors, strict=True)
                    ]
                    RagChunk.objects.bulk_create(new_rows)
                    report.chunks_created += len(new_rows)

        # 5. Delete chunks belonging to draft experiments
        if draft_chunk_ids:
            with transaction.atomic():
                deleted_count, _ = RagChunk.objects.filter(id__in=draft_chunk_ids).delete()
                report.chunks_deleted += deleted_count

        # 6. Apply collected concept summary chunks
        concept_vectors = vectors[vec_idx : vec_idx + len(concept_plan.missing_drafts)]
        if concept_plan.stale_ids or concept_plan.missing_drafts:
            with transaction.atomic():
                if concept_plan.stale_ids:
                    deleted_count, _ = RagChunk.objects.filter(
                        id__in=concept_plan.stale_ids,
                        experiment_id__isnull=True,
                    ).delete()
                    report.chunks_deleted += deleted_count

                if concept_plan.missing_drafts:
                    new_concept_rows = [
                        RagChunk(
                            experiment=None,
                            concept=concept,
                            heading=draft.heading,
                            content=draft.content,
                            embedding=vec,
                            embed_model=embed_model,
                            source_url=draft.source_url,
                            license=draft.license,
                            content_hash=draft.content_hash,
                        )
                        for (concept, draft), vec in zip(
                            concept_plan.missing_drafts, concept_vectors, strict=True
                        )
                    ]
                    RagChunk.objects.bulk_create(new_concept_rows)
                    report.chunks_created += len(new_concept_rows)

        return report
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [EMBED_ADVISORY_LOCK_KEY])
