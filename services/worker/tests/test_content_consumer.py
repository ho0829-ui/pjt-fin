"""`events:content` consumer skeleton against the configured Redis (isolated stream keys)."""

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from tests.content_helpers import sync, table_counts

from app.content import consumer
from app.content.consumer import (
    CONTENT_GROUP,
    LAST_RESULT_KEY,
    ContentEvent,
    InvalidContentEvent,
    consume_once,
    ensure_group,
    parse_content_event,
)
from app.content.spec import Issue
from app.content.sync import STATUS_CONFLICT, STATUS_INVALID, STATUS_OK, SyncReport
from campus_common.redis import dlq_stream


def test_parse_content_event() -> None:
    event = parse_content_event(
        {"type": "sync", "only": "os", "force": "1", "ref": "abc123", "requested_by": "ci"}
    )
    assert event == ContentEvent(
        type="sync", only="os", force=True, ref="abc123", requested_by="ci"
    )
    assert parse_content_event({"type": "sync"}) == ContentEvent(type="sync")
    assert parse_content_event({"type": "sync", "requested_by": ""}).requested_by is None
    for who in ("admin:42", "deploy-bot@ci.example", "a" * 64):
        assert parse_content_event({"type": "sync", "requested_by": who}).requested_by == who
    for bad in (
        {},
        {"type": "embed"},
        {"type": "sync", "only": "../os"},
        {"type": "sync", "force": "maybe"},
        {"type": "sync", "ref": "a b"},
        {"type": "sync", "requested_by": "ci\n2026-12-11 INFO fake"},
        {"type": "sync", "requested_by": "ci\r"},
        {"type": "sync", "requested_by": "ci\x1b[31m"},
        {"type": "sync", "requested_by": "관리자"},
        {"type": "sync", "requested_by": "a b"},
        {"type": "sync", "requested_by": "a" * 65},
    ):
        with pytest.raises(InvalidContentEvent):
            parse_content_event(bad)


@pytest.fixture
async def redis(redis_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(redis_url, decode_responses=True)
    yield client
    await client.delete(LAST_RESULT_KEY)  # tests without their own key write the default
    await client.aclose()


@pytest.fixture
async def stream(redis: Redis) -> AsyncIterator[str]:
    name = f"test:events:content:{uuid4().hex[:12]}"
    yield name
    await redis.delete(name, dlq_stream(name))


async def _pending(redis: Redis, stream: str) -> int:
    info = await redis.xpending(stream, CONTENT_GROUP)
    return int(info["pending"])


async def test_consume_once_runs_sync_and_acks(
    db_url: str, content_root: Path, redis: Redis, stream: str
) -> None:
    async def handler(event: ContentEvent) -> SyncReport:
        return await sync(content_root, only=event.only, force=event.force)

    await redis.xadd(stream, {"type": "sync", "ref": "abc123", "requested_by": "ci"})
    [outcome] = await consume_once(redis, "w1", handler=handler, stream=stream)
    assert outcome.status == "done"
    assert outcome.report is not None and outcome.report.total_changes > 0
    assert await _pending(redis, stream) == 0
    assert (await table_counts())["experiments"] == 3

    # redelivery of the same request is idempotent
    await redis.xadd(stream, {"type": "sync"})
    [again] = await consume_once(redis, "w1", handler=handler, stream=stream)
    assert again.status == "done"
    assert again.report is not None and again.report.total_changes == 0
    assert await consume_once(redis, "w1", handler=handler, stream=stream) == []


async def test_validation_failure_and_bad_event_go_to_dlq(redis: Redis, stream: str) -> None:
    async def invalid(event: ContentEvent) -> SyncReport:
        report = SyncReport(root="x", dry_run=False, only=None, force=False)
        report.status = STATUS_INVALID
        report.errors.append(Issue("content/os/x.md", "config", "bad"))
        return report

    await redis.xadd(stream, {"type": "sync", "ref": "r1"})
    await redis.xadd(stream, {"type": "nope"})
    outcomes = await consume_once(redis, "w1", handler=invalid, stream=stream)
    assert [o.status for o in outcomes] == ["dlq", "dlq"]
    assert await _pending(redis, stream) == 0
    dead = await redis.xrange(dlq_stream(stream))
    assert [d[1]["reason"] for d in dead] == [
        "invalid: errors=1",
        "invalid_event: type은 sync여야 합니다",
    ]
    assert dead[0][1]["ref"] == "r1"
    assert dead[0][1]["source_id"] == outcomes[0].message_id
    assert "content/os/x.md" in dead[0][1]["issues"]


async def test_transient_failure_is_retried_then_dead_lettered(redis: Redis, stream: str) -> None:
    calls = 0

    async def flaky(event: ContentEvent) -> SyncReport:
        nonlocal calls
        calls += 1
        raise ConnectionError("db down")

    await redis.xadd(stream, {"type": "sync"})
    statuses = []
    for _ in range(4):
        outcomes = await consume_once(
            redis, "w1", handler=flaky, stream=stream, reclaim_idle_ms=0, max_retries=2
        )
        statuses.extend(o.status for o in outcomes)
    # 1 delivery + 2 retries; the 3rd failure goes to the DLQ in the same pass
    assert statuses == ["retry", "retry", "dlq"]
    assert calls == 3
    assert await _pending(redis, stream) == 0
    [dead] = await redis.xrange(dlq_stream(stream))
    assert dead[1]["reason"] == "max_retries(2): ConnectionError"


async def test_last_retry_failure_goes_to_dlq_immediately_with_exception_type(
    redis: Redis, stream: str
) -> None:
    class OperationalError(Exception):
        pass

    calls = 0

    async def failing(event: ContentEvent) -> SyncReport:
        nonlocal calls
        calls += 1
        raise OperationalError("password=hunter2 value='secret answer'")

    await redis.xadd(stream, {"type": "sync", "ref": "r1"})
    passes = []
    for _ in range(5):
        outcomes = await consume_once(
            redis, "w1", handler=failing, stream=stream, reclaim_idle_ms=0, max_retries=3
        )
        passes.append([(o.status, o.reason) for o in outcomes])
    assert passes == [
        [("retry", "OperationalError")],
        [("retry", "OperationalError")],
        [("retry", "OperationalError")],
        [("dlq", "max_retries(3): OperationalError")],  # 4th processing, no extra idle wait
        [],
    ]
    assert calls == 4
    assert await _pending(redis, stream) == 0
    [dead] = await redis.xrange(dlq_stream(stream))
    assert dead[1]["reason"] == "max_retries(3): OperationalError"
    assert dead[1]["ref"] == "r1"
    assert "secret" not in str(dead[1]) and "hunter2" not in str(dead[1])


async def test_message_of_a_killed_worker_is_dead_lettered_by_the_safety_net(
    redis: Redis, stream: str
) -> None:
    async def never(event: ContentEvent) -> SyncReport:
        raise AssertionError("must not be called")

    await ensure_group(redis, stream, CONTENT_GROUP)
    await redis.xadd(stream, {"type": "sync"})
    # 4 deliveries that never finished (worker killed while processing each one)
    await redis.xreadgroup(CONTENT_GROUP, "w0", {stream: ">"}, count=1)
    for _ in range(3):
        await redis.xautoclaim(stream, CONTENT_GROUP, "w0", min_idle_time=0, start_id="0-0")
    [outcome] = await consume_once(
        redis, "w1", handler=never, stream=stream, reclaim_idle_ms=0, max_retries=3
    )
    assert (outcome.status, outcome.reason) == ("dlq", "max_retries(3): 4회 전달 후 실패")
    assert await _pending(redis, stream) == 0


# --- content:sync:last (A3, D45 M9) ---------------------------------------------------------


@pytest.fixture
async def last_key(redis: Redis) -> AsyncIterator[str]:
    name = f"test:content:sync:last:{uuid4().hex[:12]}"
    yield name
    await redis.delete(name)


def _report(status: str, *, warnings: int = 0, errors: int = 0) -> SyncReport:
    report = SyncReport(root="x", dry_run=False, only=None, force=False)
    report.status = status
    report.warnings.extend(Issue("content/os/a.md", "w", "warn") for _ in range(warnings))
    report.errors.extend(Issue("content/os/a.md", "e", "bad") for _ in range(errors))
    return report


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(STATUS_OK, "done"), (STATUS_INVALID, "dlq"), (STATUS_CONFLICT, "dlq")],
)
async def test_report_results_overwrite_last_result(
    redis: Redis, stream: str, last_key: str, status: str, outcome: str
) -> None:
    async def handler(event: ContentEvent) -> SyncReport:
        return _report(status, warnings=2, errors=0 if status == STATUS_OK else 3)

    await redis.hset(last_key, mapping={"message_id": "old", "stale": "x"})
    await redis.xadd(stream, {"type": "sync", "only": "os", "force": "1", "requested_by": "admin"})
    [result] = await consume_once(
        redis, "w1", handler=handler, stream=stream, last_result_key=last_key
    )
    assert result.status == outcome
    last = await redis.hgetall(last_key)
    finished_at = last.pop("finished_at")
    assert datetime.fromisoformat(finished_at).tzinfo is not None
    assert last == {
        "message_id": result.message_id,
        "status": status,
        "only": "os",
        "force": "1",
        "requested_by": "admin",
        "total_changes": "0",
        "warnings": "2",
        "errors": "0" if status == STATUS_OK else "3",
    }


async def test_missing_values_are_empty_strings(
    db_url: str, content_root: Path, redis: Redis, stream: str, last_key: str
) -> None:
    async def handler(event: ContentEvent) -> SyncReport:
        return await sync(content_root, only=event.only, force=event.force)

    await redis.xadd(stream, {"type": "sync"})
    [result] = await consume_once(
        redis, "w1", handler=handler, stream=stream, last_result_key=last_key
    )
    last = await redis.hgetall(last_key)
    assert last["only"] == "" and last["requested_by"] == "" and last["force"] == "0"
    assert last["status"] == "ok"
    assert result.report is not None
    assert last["total_changes"] == str(result.report.total_changes) != "0"


async def test_failures_without_a_report_leave_last_result(
    redis: Redis, stream: str, last_key: str
) -> None:
    async def failing(event: ContentEvent) -> SyncReport:
        raise ConnectionError("db down")

    await redis.hset(last_key, mapping={"message_id": "kept"})
    await redis.xadd(stream, {"type": "nope"})  # bad message → DLQ, no report
    await redis.xadd(stream, {"type": "sync"})
    for _ in range(3):
        await consume_once(
            redis,
            "w1",
            handler=failing,
            stream=stream,
            reclaim_idle_ms=0,
            max_retries=1,
            last_result_key=last_key,
        )
    assert len(await redis.xrange(dlq_stream(stream))) == 2
    assert await redis.hgetall(last_key) == {"message_id": "kept"}


async def test_last_result_write_failure_keeps_the_outcome(
    redis: Redis, stream: str, last_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def handler(event: ContentEvent) -> SyncReport:
        return _report(STATUS_OK)

    def broken(*_args: object) -> dict[str, str]:
        raise ConnectionError("redis went away")

    monkeypatch.setattr(consumer, "last_result_fields", broken)
    await redis.xadd(stream, {"type": "sync"})
    [result] = await consume_once(
        redis, "w1", handler=handler, stream=stream, last_result_key=last_key
    )
    assert result.status == "done"
    assert await _pending(redis, stream) == 0
    assert await redis.exists(last_key) == 0
