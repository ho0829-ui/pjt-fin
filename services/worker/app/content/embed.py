"""RAG chunk reconcile (F-TA-2): make `rag_chunks` match the published experiments in the DB.

One code path covers first embedding, retries after failures, partial runs and full
re-embedding after a model change:

1. Take the reconcile lock (`pg_try_advisory_lock`, session level). If another Worker
   holds it, skip — only one reconciler runs at a time.
2. Ask the AI Service for the current embedding model (`GET /ai/v1/internal/embed`).
3. Draft experiments (retired by sync or never published) lose their chunks — `rag_chunks`
   only holds published experiments.
4. Per published experiment: chunk `experiments.content` (`chunk.py`), keep rows whose
   `(content_hash, embed_model)` already match, embed only the missing chunks — outside
   any transaction or lock — then in one short transaction lock the experiment
   (`FOR SHARE` + per-experiment advisory lock), re-check `content_hash`·`title`·`status`,
   recompute the diff and delete/insert. If the experiment changed meanwhile, or the diff
   needs a chunk that was not embedded, skip it and leave it to the next reconcile.

Experiment chunks keep `source_url`/`license` NULL: attribution comes from
`experiments.sources` via `experiment_id`. Logs carry slugs and counts only.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from sqlalchemy import delete, insert, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from app.ai_client import (
    RETRYABLE_STATUS,
    AiServiceError,
    AiServiceStopped,
    EmbedBatch,
    EmbedModelInfo,
)
from app.content.chunk import Chunk, chunk_experiment
from campus_common.db import get_engine
from campus_common.models import Building, Experiment, RagChunk
from campus_common.models.ai import EMBED_DIM

logger = logging.getLogger("app.content.embed")

# Advisory lock keys (bigint form). They cannot collide with the content sync's
# SYNC_LOCK_KEY = 0x636F6E74 ("cont"): the reconcile key differs, and per-experiment keys
# carry "ragc" in the high 32 bits (sync/reconcile keys have zero high bits).
RECONCILE_LOCK_KEY = 0x72616772  # "ragr" — session lock around one whole reconcile
CHUNK_LOCK_BASE = 0x72616763 << 32  # "ragc" << 32 | experiment id — per-experiment xact lock

PUBLISHED = "published"

STATUS_OK = "ok"
STATUS_PARTIAL = "partial"  # some experiments failed or changed meanwhile — run again
STATUS_BUSY = "busy"  # another reconcile holds the lock — nothing done

STOP_REASON = "중지 요청 — 다음 조정에서 다시"

T_CHUNKS = RagChunk.__table__
T_EXPERIMENTS = Experiment.__table__
T_BUILDINGS = Building.__table__


class Embedder(Protocol):
    async def embed_model(self) -> EmbedModelInfo: ...

    async def embed(self, texts: Sequence[str]) -> EmbedBatch: ...


class ReconcileUsageError(Exception):
    """Bad arguments such as an unknown --only building (CLI exit code 2)."""


class ReconcileAbort(Exception):
    """The run cannot continue (AI unusable, model changed). Message is safe to log."""


@dataclass
class ExperimentResult:
    id: int
    slug: str
    building: str
    # updated | removed (draft) | planned (dry-run) | failed | changed (edited during the run)
    status: str
    chunks: int = 0
    created: int = 0
    kept: int = 0
    deleted: int = 0
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EmbedReport:
    dry_run: bool
    only: str | None
    all: bool
    status: str = STATUS_OK
    model: str | None = None
    dim: int | None = None
    ai_mode: str | None = None
    published: int = 0
    unchanged: int = 0
    chunks: int = 0
    created: int = 0
    kept: int = 0
    deleted: int = 0
    embedded_texts: int = 0
    requests: int = 0
    tokens: int = 0
    experiments: list[ExperimentResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def failed(self) -> list[ExperimentResult]:
        return [e for e in self.experiments if e.status in {"failed", "changed"}]

    def to_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in asdict(self).items() if k != "experiments"}
        out["ok"] = self.ok
        out["experiments"] = [e.to_dict() for e in self.experiments]
        return out


@dataclass
class _Target:
    id: int
    slug: str
    building: str
    title: str
    content_hash: str
    chunks: list[Chunk]


@dataclass
class _Row:
    id: int
    content_hash: str
    embed_model: str


def _plan(
    desired: list[Chunk], rows: list[_Row], model: str, *, everything: bool
) -> tuple[list[Chunk], list[int], int]:
    """(chunks to insert, row ids to delete, rows kept) for one experiment."""
    wanted = {c.content_hash for c in desired}
    keep: dict[str, int] = {}
    if not everything:
        for row in sorted(rows, key=lambda r: r.id):
            if row.embed_model == model and row.content_hash in wanted:
                keep.setdefault(row.content_hash, row.id)
    kept_ids = set(keep.values())
    to_delete = [r.id for r in rows if r.id not in kept_ids]
    to_insert = [c for c in desired if c.content_hash not in keep]
    return to_insert, to_delete, len(kept_ids)


def _abort_on(exc: AiServiceError) -> bool:
    """Errors that will hit every experiment (AI down, auth) stop the run."""
    return (
        exc.status is None
        or exc.status in RETRYABLE_STATUS
        or exc.status in {401, 403}
        or (exc.status >= 500)
    )


class _Reconciler:
    def __init__(
        self,
        engine: AsyncEngine,
        embedder: Embedder,
        report: EmbedReport,
        stop: asyncio.Event | None,
    ) -> None:
        self.factory = async_sessionmaker(engine, expire_on_commit=False)
        self.embedder = embedder
        self.report = report
        self.stop = stop
        self.model = ""

    async def run(self) -> None:
        targets, drafts, rows = await self._load()
        self.report.published = len(targets)
        # Draft chunks go first: removing them needs no AI call.
        for exp_id, slug, building in drafts:
            await self._remove(exp_id, slug, building, rows.get(exp_id, []))

        info = await self.embedder.embed_model()
        if info.dim != EMBED_DIM:
            raise ReconcileAbort(
                f"임베딩 차원 {info.dim} ≠ {EMBED_DIM} (D33) — AI 설정을 확인하세요"
            )
        self.model = info.model
        self.report.model, self.report.dim, self.report.ai_mode = info.model, info.dim, info.ai_mode

        aborted: str | None = None
        for target in targets:
            stopping = self.stop is not None and self.stop.is_set()
            # After an abort or a stop request, experiments that need no embedding
            # (unchanged, or rows to delete only) are still reconciled.
            blocked = aborted or (STOP_REASON if stopping else None)
            try:
                await self._reconcile(target, rows.get(target.id, []), blocked=blocked)
            except AiServiceStopped:
                # SIGTERM while embedding: same as stopping at the experiment boundary — the
                # next reconcile redoes it; not an AI outage (no abort message).
                self._fail(target, STOP_REASON)
            except AiServiceError as exc:
                self._fail(target, str(exc))
                if _abort_on(exc):
                    aborted = f"AI 서비스 사용 불가로 중단 — 다음 조정에서 다시 ({exc})"
            except ReconcileAbort as exc:
                self._fail(target, str(exc))
                aborted = str(exc)
        if aborted is not None:
            self.report.errors.append(aborted)

    async def _load(
        self,
    ) -> tuple[list[_Target], list[tuple[int, str, str]], dict[int, list[_Row]]]:
        only = self.report.only
        async with self.factory() as session:
            building_filter = []
            if only is not None:
                building_id = (
                    await session.execute(
                        select(T_BUILDINGS.c.id).where(T_BUILDINGS.c.slug == only)
                    )
                ).scalar_one_or_none()
                if building_id is None:
                    raise ReconcileUsageError(f"--only: DB에 없는 건물입니다: {only}")
                building_filter = [T_EXPERIMENTS.c.building_id == building_id]
            exp_rows = (
                await session.execute(
                    select(
                        T_EXPERIMENTS.c.id,
                        T_EXPERIMENTS.c.slug,
                        T_EXPERIMENTS.c.title,
                        T_EXPERIMENTS.c.content,
                        T_EXPERIMENTS.c.content_hash,
                        T_EXPERIMENTS.c.status,
                        T_BUILDINGS.c.slug.label("building"),
                    )
                    .join(T_BUILDINGS, T_BUILDINGS.c.id == T_EXPERIMENTS.c.building_id)
                    .where(*building_filter)
                    .order_by(T_BUILDINGS.c.slug, T_EXPERIMENTS.c.slug)
                )
            ).all()
            chunk_rows = (
                await session.execute(
                    select(
                        T_CHUNKS.c.id,
                        T_CHUNKS.c.experiment_id,
                        T_CHUNKS.c.content_hash,
                        T_CHUNKS.c.embed_model,
                    ).where(T_CHUNKS.c.experiment_id.is_not(None))
                )
            ).all()
        rows: dict[int, list[_Row]] = {}
        for r in chunk_rows:
            rows.setdefault(r.experiment_id, []).append(_Row(r.id, r.content_hash, r.embed_model))
        targets: list[_Target] = []
        drafts: list[tuple[int, str, str]] = []
        for e in exp_rows:
            if e.status == PUBLISHED:
                targets.append(
                    _Target(
                        id=e.id,
                        slug=e.slug,
                        building=e.building,
                        title=e.title,
                        content_hash=e.content_hash,
                        chunks=chunk_experiment(e.title, e.content),
                    )
                )
            elif e.id in rows:
                drafts.append((e.id, e.slug, e.building))
        return targets, drafts, rows

    def _fail(self, target: _Target, reason: str) -> None:
        self.report.experiments.append(
            ExperimentResult(
                id=target.id,
                slug=target.slug,
                building=target.building,
                status="failed",
                chunks=len(target.chunks),
                reason=reason,
            )
        )

    async def _lock_experiment(self, session: AsyncSession, exp_id: int) -> Any:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:k)"), {"k": CHUNK_LOCK_BASE + exp_id}
        )
        return (
            await session.execute(
                select(T_EXPERIMENTS.c.title, T_EXPERIMENTS.c.content_hash, T_EXPERIMENTS.c.status)
                .where(T_EXPERIMENTS.c.id == exp_id)
                .with_for_update(read=True)
            )
        ).one_or_none()

    async def _chunk_rows(self, session: AsyncSession, exp_id: int) -> list[_Row]:
        result = await session.execute(
            select(T_CHUNKS.c.id, T_CHUNKS.c.content_hash, T_CHUNKS.c.embed_model).where(
                T_CHUNKS.c.experiment_id == exp_id
            )
        )
        return [_Row(r.id, r.content_hash, r.embed_model) for r in result]

    async def _remove(self, exp_id: int, slug: str, building: str, rows: list[_Row]) -> None:
        result = ExperimentResult(id=exp_id, slug=slug, building=building, status="removed")
        if self.report.dry_run:
            result.status, result.deleted = "planned", len(rows)
        else:
            async with self.factory() as session, session.begin():
                current = await self._lock_experiment(session, exp_id)
                if current is None or current.status == PUBLISHED:
                    return  # re-published meanwhile: the next reconcile embeds it
                deleted = await session.execute(
                    delete(T_CHUNKS).where(T_CHUNKS.c.experiment_id == exp_id)
                )
                result.deleted = deleted.rowcount or 0  # type: ignore[attr-defined]
        self.report.deleted += result.deleted
        self.report.experiments.append(result)

    async def _reconcile(self, target: _Target, rows: list[_Row], *, blocked: str | None) -> None:
        everything = self.report.all
        to_insert, to_delete, kept = _plan(target.chunks, rows, self.model, everything=everything)
        self.report.chunks += len(target.chunks)
        if not to_insert and not to_delete:
            self.report.unchanged += 1
            self.report.kept += kept
            return
        result = ExperimentResult(
            id=target.id,
            slug=target.slug,
            building=target.building,
            status="planned",
            chunks=len(target.chunks),
            created=len(to_insert),
            kept=kept,
            deleted=len(to_delete),
        )
        if self.report.dry_run:
            self.report.embedded_texts += len(to_insert)
            self._count(result)
            return
        if to_insert and blocked is not None:
            self._fail(target, blocked)
            return

        vectors: dict[str, list[float]] = {}
        if to_insert:
            # Network call: no transaction or lock is open here.
            batch = await self.embedder.embed([c.embed_text for c in to_insert])
            if batch.model != self.model or batch.dim != EMBED_DIM:
                raise ReconcileAbort("임베딩 도중 AI 모델이 바뀌었습니다 — 다음 조정에서 다시")
            if len(batch.vectors) != len(to_insert):
                raise AiServiceError("임베딩 응답 개수가 요청과 다릅니다", status=200)
            vectors = {c.content_hash: v for c, v in zip(to_insert, batch.vectors, strict=True)}
            self.report.embedded_texts += len(to_insert)
            self.report.requests += batch.requests
            self.report.tokens += batch.tokens

        async with self.factory() as session, session.begin():
            current = await self._lock_experiment(session, target.id)
            if (
                current is None
                or current.status != PUBLISHED
                or current.content_hash != target.content_hash
                or current.title != target.title
            ):
                result.status, result.reason = "changed", "조정 중 실험이 바뀌어 건너뜀 — 다시 조정"
                result.created = result.deleted = 0
                self.report.experiments.append(result)
                return
            rows_now = await self._chunk_rows(session, target.id)
            insert_now, delete_now, kept_now = _plan(
                target.chunks, rows_now, self.model, everything=everything
            )
            if any(c.content_hash not in vectors for c in insert_now):
                result.status, result.reason = "changed", "청크가 바뀌어 건너뜀 — 다시 조정"
                result.created = result.deleted = 0
                self.report.experiments.append(result)
                return
            if delete_now:
                await session.execute(delete(T_CHUNKS).where(T_CHUNKS.c.id.in_(delete_now)))
            if insert_now:
                await session.execute(
                    insert(T_CHUNKS),
                    [
                        {
                            "experiment_id": target.id,
                            "heading": c.heading,
                            "content": c.content,
                            "embedding": vectors[c.content_hash],
                            "embed_model": self.model,
                            "source_url": None,
                            "license": None,
                            "content_hash": c.content_hash,
                        }
                        for c in insert_now
                    ],
                )
        result.status = "updated"
        result.created, result.deleted, result.kept = len(insert_now), len(delete_now), kept_now
        self._count(result)

    def _count(self, result: ExperimentResult) -> None:
        self.report.created += result.created
        self.report.deleted += result.deleted
        self.report.kept += result.kept
        self.report.experiments.append(result)


async def _discard(conn: AsyncConnection) -> None:
    """Close `conn` instead of returning it to the pool: the session (and with it any
    session-level advisory lock) ends. Called while another exception is propagating, so a
    failure here is logged and must not replace that exception."""
    try:
        await conn.invalidate()
    except Exception as exc:
        logger.warning(
            "could not invalidate the reconcile lock connection (%s)", type(exc).__name__
        )


async def _try_lock(conn: AsyncConnection) -> bool:
    try:
        got = (
            await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": RECONCILE_LOCK_KEY})
        ).scalar_one()
        await conn.commit()  # session-level lock survives; do not sit idle in a transaction
    except BaseException:  # incl. CancelledError: the lock may already be held
        await _discard(conn)
        raise
    return bool(got)


async def _unlock(conn: AsyncConnection) -> None:
    try:
        await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RECONCILE_LOCK_KEY})
        await conn.commit()
    except BaseException:
        # Any exception — CancelledError (task cancelled, timeout) included: never hand a
        # connection that may still hold the lock back to the pool.
        await _discard(conn)
        raise


async def run_reconcile(
    embedder: Embedder,
    *,
    only: str | None = None,
    all_: bool = False,
    dry_run: bool = False,
    engine: AsyncEngine | None = None,
    stop: asyncio.Event | None = None,
) -> EmbedReport:
    """Reconcile `rag_chunks` with the DB. Raises AiServiceError / ReconcileAbort when the
    run cannot start (model lookup failed, wrong dimension), ReconcileUsageError for a bad
    `only`. Per-experiment failures are reported, not raised (status=partial)."""
    eng = engine or get_engine()
    report = EmbedReport(dry_run=dry_run, only=only, all=all_)
    if dry_run:  # read-only: no lock, so it works while a Worker is reconciling
        await _Reconciler(eng, embedder, report, stop).run()
    else:
        async with eng.connect() as lock_conn:
            if not await _try_lock(lock_conn):
                report.status = STATUS_BUSY
                report.errors.append("다른 조정이 실행 중이라 건너뜀")
                _log(report)
                return report
            try:
                await _Reconciler(eng, embedder, report, stop).run()
            finally:
                await _unlock(lock_conn)
    if report.failed or report.errors:
        report.status = STATUS_PARTIAL
    _log(report)
    return report


def _log(report: EmbedReport) -> None:
    # Slugs and counts only — never chunk text.
    logger.info(
        "rag reconcile status=%s dry_run=%s only=%s all=%s model=%s published=%d unchanged=%d "
        "created=%d kept=%d deleted=%d embedded_texts=%d requests=%d tokens=%d experiments=%s",
        report.status,
        report.dry_run,
        report.only or "-",
        report.all,
        report.model or "-",
        report.published,
        report.unchanged,
        report.created,
        report.kept,
        report.deleted,
        report.embedded_texts,
        report.requests,
        report.tokens,
        ",".join(f"{e.slug}:{e.status}" for e in report.experiments) or "-",
    )
