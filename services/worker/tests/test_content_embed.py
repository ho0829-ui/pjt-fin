"""RAG chunk reconcile (F-TA-2) against a throwaway DB, with an in-process fake embedder."""

import asyncio
import json
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from tests.content_helpers import edit_front_matter, execute, fetch, read_front_matter, sync
from tests.fake_embedder import FakeEmbedder

from app.ai_client import AiServiceError, AiServiceStopped, EmbedBatch
from app.content.chunk import chunk_experiment
from app.content.embed import (
    RECONCILE_LOCK_KEY,
    STATUS_BUSY,
    STATUS_OK,
    STATUS_PARTIAL,
    STOP_REASON,
    ReconcileAbort,
    ReconcileUsageError,
    _try_lock,
    _unlock,
    run_reconcile,
)

CPU = "os/cpu-scheduling.md"
TCP = "network/tcp-handshake.md"
CPU_SOURCES = [
    {
        "title": "Scheduling (computing) - Wikipedia",
        "url": "https://en.wikipedia.org/wiki/Scheduling_(computing)",
        "license": "CC BY-SA 4.0",
    }
]
# fixture bodies: cpu-scheduling 2 sections, tcp-handshake 2, cache-toggle 1
FIXTURE_CHUNKS = {"cpu-scheduling": 2, "tcp-handshake": 2, "cache-toggle": 1}


async def chunk_rows() -> list[Any]:
    return await fetch(
        "SELECT c.id, e.slug, c.heading, c.content, c.embed_model, c.source_url, c.license, "
        "c.content_hash, vector_dims(c.embedding) AS dims, e.sources "
        "FROM rag_chunks c JOIN experiments e ON e.id = c.experiment_id ORDER BY c.id"
    )


async def per_experiment() -> dict[str, int]:
    rows = await chunk_rows()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.slug] = counts.get(row.slug, 0) + 1
    return counts


async def synced(content_root: Path) -> None:
    report = await sync(content_root)
    assert report.ok and report.committed


async def test_sync_then_embed_creates_chunks_with_model_and_sources(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    embedder = FakeEmbedder()
    report = await run_reconcile(embedder)

    assert report.status == STATUS_OK
    assert (report.model, report.dim, report.published) == ("mock", 1536, 3)
    assert report.created == report.embedded_texts == 5 and report.deleted == 0
    assert embedder.info_calls == 1 and len(embedder.calls) == 3 and embedder.texts == 5
    assert await per_experiment() == FIXTURE_CHUNKS

    rows = await chunk_rows()
    assert {r.embed_model for r in rows} == {"mock"}
    assert {r.dims for r in rows} == {1536}
    assert {(r.source_url, r.license) for r in rows} == {(None, None)}
    cpu = [r for r in rows if r.slug == "cpu-scheduling"]
    assert [r.heading for r in cpu] == ["개념 소개", "실험 방법"]
    assert all(r.sources == CPU_SOURCES for r in cpu)
    assert all(r.sources == [] for r in rows if r.slug == "cache-toggle")
    body = (await fetch("SELECT content FROM experiments WHERE slug = 'cpu-scheduling'"))[0][0]
    expected = chunk_experiment("CPU 스케줄링 실험실", body)
    assert [r.content_hash for r in cpu] == [c.content_hash for c in expected]


async def test_second_embed_makes_no_calls(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    await run_reconcile(FakeEmbedder())
    before = await chunk_rows()

    embedder = FakeEmbedder()
    report = await run_reconcile(embedder)
    assert report.status == STATUS_OK
    assert embedder.calls == [] and embedder.info_calls == 1
    assert (report.unchanged, report.kept, report.created, report.deleted) == (3, 5, 0, 0)
    assert report.experiments == []
    assert await chunk_rows() == before


async def test_editing_one_section_reembeds_only_that_chunk(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    await run_reconcile(FakeEmbedder())
    before = {r.id: r for r in await chunk_rows()}

    path = content_root / CPU
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "간트 차트를 비교한다.", "간트 차트와 평균 대기 시간을 비교한다."
        ),
        encoding="utf-8",
    )
    sync_report = await sync(content_root)
    assert [c.slug for c in sync_report.changed_experiments] == ["cpu-scheduling"]

    embedder = FakeEmbedder()
    report = await run_reconcile(embedder)
    assert report.status == STATUS_OK
    assert embedder.texts == 1 and "평균 대기 시간" in embedder.calls[0][0]
    [changed] = report.experiments
    assert (changed.slug, changed.created, changed.kept, changed.deleted) == (
        "cpu-scheduling",
        1,
        1,
        1,
    )
    after = {r.id: r for r in await chunk_rows()}
    unchanged_ids = {
        i for i, r in before.items() if r.heading != "실험 방법" or r.slug != "cpu-scheduling"
    }
    assert unchanged_ids <= after.keys()  # every other row kept its id (not rewritten)
    assert len(after) == 5


async def test_retired_and_draft_experiments_lose_their_chunks(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    await run_reconcile(FakeEmbedder())

    (content_root / TCP).unlink()  # sync retires it (draft)
    edit_front_matter(  # and this one is unpublished by hand
        content_root / "control-room/cache-toggle.md", lambda fm: fm.update(status="draft")
    )
    sync_report = await sync(content_root)
    assert {(c.slug, c.change) for c in sync_report.changed_experiments} == {
        ("tcp-handshake", "retired"),
        ("cache-toggle", "updated"),
    }

    embedder = FakeEmbedder()
    report = await run_reconcile(embedder)
    assert report.status == STATUS_OK and embedder.calls == []
    assert {(e.slug, e.status, e.deleted) for e in report.experiments} == {
        ("tcp-handshake", "removed", 2),
        ("cache-toggle", "removed", 1),
    }
    assert await per_experiment() == {"cpu-scheduling": 2}

    # publishing again re-embeds it
    edit_front_matter(
        content_root / "control-room/cache-toggle.md", lambda fm: fm.update(status="published")
    )
    await synced(content_root)
    again = FakeEmbedder()
    await run_reconcile(again)
    assert again.texts == 1
    assert await per_experiment() == {"cpu-scheduling": 2, "cache-toggle": 1}


async def test_model_change_reembeds_everything(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    await run_reconcile(FakeEmbedder())

    live = FakeEmbedder(model="text-embedding-3-small")
    report = await run_reconcile(live)
    assert report.status == STATUS_OK
    assert live.texts == 5 and (report.created, report.deleted, report.kept) == (5, 5, 0)
    rows = await chunk_rows()
    assert len(rows) == 5 and {r.embed_model for r in rows} == {"text-embedding-3-small"}

    # --all re-embeds even when hash and model match
    forced = FakeEmbedder(model="text-embedding-3-small")
    report = await run_reconcile(forced, all_=True)
    assert forced.texts == 5 and (report.created, report.deleted) == (5, 5)
    assert len(await chunk_rows()) == 5


async def test_ai_failure_keeps_sync_and_next_reconcile_recovers(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    broken = FakeEmbedder()
    broken.fail = AiServiceError("AI 서비스 연결 실패 (ConnectError)")
    broken.fail_after = 1  # first experiment succeeds, then the AI goes down
    report = await run_reconcile(broken)

    assert report.status == STATUS_PARTIAL
    assert len(broken.calls) == 1  # stops after the first transient failure, no retry storm
    assert [e.status for e in report.experiments].count("failed") == 2
    assert report.errors and "다음 조정" in report.errors[0]
    assert sum((await per_experiment()).values()) == 1 + 0  # one experiment done atomically
    assert len(await fetch("SELECT 1 FROM experiments WHERE status = 'published'")) == 3

    fixed = FakeEmbedder()
    report = await run_reconcile(fixed)
    assert report.status == STATUS_OK
    assert await per_experiment() == FIXTURE_CHUNKS
    assert fixed.texts == 4  # only what was missing


async def test_model_lookup_failure_or_wrong_dimension_raise(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    down = FakeEmbedder()
    down.fail = AiServiceError("AI 서비스 연결 실패 (ConnectError)")
    with pytest.raises(AiServiceError):
        await run_reconcile(down)
    with pytest.raises(ReconcileAbort):
        await run_reconcile(FakeEmbedder(dim=3072))
    assert await chunk_rows() == []
    # the reconcile lock was released both times
    assert (await run_reconcile(FakeEmbedder())).status == STATUS_OK


async def test_dry_run_and_only(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    embedder = FakeEmbedder()
    report = await run_reconcile(embedder, dry_run=True)
    assert report.status == STATUS_OK and report.embedded_texts == 5 and report.created == 5
    assert embedder.calls == [] and await chunk_rows() == []

    only = FakeEmbedder()
    report = await run_reconcile(only, only="os")
    assert report.published == 1 and only.texts == 2
    assert await per_experiment() == {"cpu-scheduling": 2}
    with pytest.raises(ReconcileUsageError):
        await run_reconcile(FakeEmbedder(), only="nowhere")


async def test_reconcile_lock_lets_only_one_worker_run(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    dsn = make_url(db_url).set(drivername="postgresql").render_as_string(hide_password=False)
    holder = await asyncpg.connect(dsn)
    try:
        assert await holder.fetchval("SELECT pg_try_advisory_lock($1)", RECONCILE_LOCK_KEY)
        blocked = FakeEmbedder()
        report = await run_reconcile(blocked)
        assert report.status == STATUS_BUSY
        assert blocked.info_calls == 0 and blocked.calls == []
    finally:
        await holder.close()

    # two Workers at once (start-up reconcile on both): exactly one embeds
    first, second = FakeEmbedder(), FakeEmbedder()
    first.delay = second.delay = 0.2
    reports = await asyncio.gather(run_reconcile(first), run_reconcile(second))
    assert sorted(r.status for r in reports) == [STATUS_BUSY, STATUS_OK]
    assert first.texts + second.texts == 5
    assert await per_experiment() == FIXTURE_CHUNKS


async def test_embedding_runs_outside_transactions_and_skips_changed_experiment(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    embedder = FakeEmbedder()

    async def concurrent_sync_update() -> None:
        # A sync updating the experiment row while the network call is in flight must not
        # wait for the reconcile (no lock is held during embedding).
        if len(embedder.calls) == 1:
            await asyncio.wait_for(
                execute(
                    "UPDATE experiments SET content_hash = 'edited-meanwhile', "
                    "content = content || E'\\n\\n## 추가\\n새 절' WHERE slug = 'cache-toggle'"
                ),
                timeout=5,
            )

    embedder.before_return = concurrent_sync_update
    report = await run_reconcile(embedder)
    assert report.status == STATUS_PARTIAL
    changed = [e for e in report.experiments if e.status == "changed"]
    assert [e.slug for e in changed] == ["cache-toggle"]
    assert "cache-toggle" not in await per_experiment()

    follow_up = FakeEmbedder()
    assert (await run_reconcile(follow_up)).status == STATUS_OK
    assert follow_up.texts == 2  # the new version of cache-toggle (2 sections)
    assert (await per_experiment())["cache-toggle"] == 2


async def test_sync_stores_and_backfills_sources(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    rows = await fetch("SELECT slug, sources FROM experiments ORDER BY slug")
    assert dict(rows)["cpu-scheduling"] == CPU_SOURCES
    front, _ = read_front_matter(content_root / TCP)
    assert dict(rows)["tcp-handshake"] == front["sources"]

    # rows synced before migration 0005 (sources = []) are filled without --force
    await execute("UPDATE experiments SET sources = '[]'::jsonb")
    report = await sync(content_root)
    assert report.counts["experiments"].updated == 2  # the two with sources
    assert dict(await fetch("SELECT slug, sources FROM experiments"))["cpu-scheduling"] == (
        CPU_SOURCES
    )
    assert (await sync(content_root)).total_changes == 0


async def test_cli_embed(
    db_url: str,
    content_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.content import __main__ as cli
    from campus_common.config import get_settings
    from campus_common.db import dispose_engine

    await synced(content_root)
    await dispose_engine()

    class _Ctx(FakeEmbedder):
        async def __aenter__(self) -> "_Ctx":
            return self

        async def __aexit__(self, *exc: object) -> None:
            return None

    fake = _Ctx()
    monkeypatch.setattr(cli.AiClient, "from_settings", classmethod(lambda cls: fake))
    assert await asyncio.to_thread(cli.main, ["embed", "--dry-run", "--json"]) == cli.EXIT_OK
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] and dry["embedded_texts"] == 5 and fake.calls == []

    assert await asyncio.to_thread(cli.main, ["embed"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "model=mock" in out and "result: OK — 5 chunk(s) embedded" in out

    monkeypatch.undo()
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")
    get_settings.cache_clear()
    try:
        assert await asyncio.to_thread(cli.main, ["embed"]) == cli.EXIT_ERROR
        assert "INTERNAL_API_TOKEN" in capsys.readouterr().err
    finally:
        get_settings.cache_clear()


async def test_ai_down_still_removes_drafts_and_deletion_only_changes(
    db_url: str, content_root: Path
) -> None:
    await synced(content_root)
    await run_reconcile(FakeEmbedder())

    (content_root / TCP).unlink()  # retired → its chunks must go even with the AI down
    cpu = content_root / CPU
    text = cpu.read_text(encoding="utf-8")
    cpu.write_text(text[: text.index("## 실험 방법")], encoding="utf-8")  # deletion only
    cache = content_root / "control-room/cache-toggle.md"
    cache.write_text(cache.read_text(encoding="utf-8") + "\n## 추가\n새 절.\n", encoding="utf-8")
    await synced(content_root)

    down = FakeEmbedder()
    down.fail = AiServiceError("AI 서비스 연결 실패 (ConnectError)")
    with pytest.raises(AiServiceError):  # model lookup fails …
        await run_reconcile(down)
    assert "tcp-handshake" not in await per_experiment()  # … after draft cleanup

    flaky = FakeEmbedder()
    flaky.fail = AiServiceError("AI 서비스 오류 HTTP 503 AI_UNAVAILABLE", status=503)
    flaky.fail_after = 0  # model lookup works, every embed call fails
    report = await run_reconcile(flaky)
    assert report.status == STATUS_PARTIAL
    by_slug = {e.slug: e for e in report.experiments}
    assert by_slug["cache-toggle"].status == "failed"
    assert (by_slug["cpu-scheduling"].status, by_slug["cpu-scheduling"].deleted) == ("updated", 1)
    assert await per_experiment() == {"cache-toggle": 1, "cpu-scheduling": 1}

    fixed = FakeEmbedder()
    assert (await run_reconcile(fixed)).status == STATUS_OK
    assert fixed.texts == 1  # only the new cache-toggle section
    assert await per_experiment() == {"cache-toggle": 2, "cpu-scheduling": 1}


@pytest.mark.parametrize("phase", ["unlock", "lock-commit"])
async def test_cancel_while_locking_or_unlocking_does_not_leak_the_reconcile_lock(
    db_url: str, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    """CancelledError is a BaseException: the lock connection must still be discarded,
    never returned to the pool while it holds the session-level advisory lock."""
    engine = create_async_engine(db_url, pool_size=2)
    real_execute, real_commit = AsyncConnection.execute, AsyncConnection.commit
    reached, never = asyncio.Event(), asyncio.Event()
    locked = {"yes": False}

    async def execute(self: AsyncConnection, statement: Any, *args: Any, **kwargs: Any) -> Any:
        if phase == "unlock" and "pg_advisory_unlock" in str(statement):
            reached.set()
            await never.wait()  # task.cancel() lands here
        result = await real_execute(self, statement, *args, **kwargs)
        if "pg_try_advisory_lock" in str(statement):
            locked["yes"] = True
        return result

    async def commit(self: AsyncConnection) -> None:
        if phase == "lock-commit" and locked["yes"]:
            reached.set()
            await never.wait()  # the lock is held, the commit never finishes
        await real_commit(self)

    async def lock_then_unlock() -> None:
        async with engine.connect() as conn:
            assert await _try_lock(conn)
            await _unlock(conn)

    dsn = make_url(db_url).set(drivername="postgresql").render_as_string(hide_password=False)
    try:
        monkeypatch.setattr(AsyncConnection, "execute", execute)
        monkeypatch.setattr(AsyncConnection, "commit", commit)
        task = asyncio.create_task(lock_then_unlock())
        await asyncio.wait_for(reached.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        monkeypatch.undo()

        other = await asyncpg.connect(dsn)  # another Worker
        try:
            assert await other.fetchval("SELECT pg_try_advisory_lock($1)", RECONCILE_LOCK_KEY)
            assert await other.fetchval("SELECT pg_advisory_unlock($1)", RECONCILE_LOCK_KEY)
        finally:
            await other.close()
        # the pool holds no connection that kept the lock (no re-entrant grab either)
        async with engine.connect() as conn:
            assert await _try_lock(conn)
            await _unlock(conn)
            held = await conn.scalar(
                text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")
            )
            assert held == 0
    finally:
        await engine.dispose()


async def test_stop_while_embedding_is_not_an_ai_outage(db_url: str, content_root: Path) -> None:
    await synced(content_root)
    stop = asyncio.Event()

    class StoppedMidway(FakeEmbedder):
        async def embed(self, texts: Any) -> EmbedBatch:
            if len(self.calls) == 1:  # SIGTERM while the 2nd experiment is being embedded
                stop.set()
                raise AiServiceStopped()
            return await super().embed(texts)

    report = await run_reconcile(StoppedMidway(), stop=stop)
    assert report.status == STATUS_PARTIAL
    assert report.errors == []  # no "AI 서비스 사용 불가로 중단"
    assert [(e.slug, e.status, e.reason) for e in report.experiments] == [
        ("cache-toggle", "updated", None),
        ("tcp-handshake", "failed", STOP_REASON),
        ("cpu-scheduling", "failed", STOP_REASON),
    ]
    # the next run redoes what was left
    again = FakeEmbedder()
    assert (await run_reconcile(again)).status == STATUS_OK
    assert again.texts == 4 and await per_experiment() == FIXTURE_CHUNKS
