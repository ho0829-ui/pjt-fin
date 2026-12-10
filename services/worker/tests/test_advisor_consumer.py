"""`events:attempt` consumer (group `advisor`): parse, ACK/DLQ/retry routing, XAUTOCLAIM,
concurrency, SIGTERM, XTRIM, and the AI client call (isolated stream keys)."""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator, Callable
from typing import Any
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis

from app.advisor import consumer as advisor_consumer
from app.advisor.consumer import (
    ADVISOR_GROUP,
    ADVISOR_READ_TIMEOUT_SEC,
    TRIM_MAXLEN,
    AdvisorCaller,
    AttemptEvent,
    InvalidAttemptEvent,
    consume_once,
    parse_attempt_event,
    run_attempt_loop,
    trim,
)
from app.ai_client import (
    ADVISOR_RUN_PATH,
    AdvisorRun,
    AiClient,
    AiServiceConfigError,
    AiServiceError,
    AiServiceStopped,
)
from app.streams import ensure_group
from campus_common.config import get_settings
from campus_common.redis import dlq_stream

FIELDS = {
    "attempt_id": "41",
    "user_id": "7",
    "question_id": "1001",
    "is_correct": "0",
    "context": "experiment",
}


def _run(status: str = "completed", reason: str | None = None) -> AdvisorRun:
    return AdvisorRun(
        status=status,
        reason=reason,
        agent_run_id=1 if status != "skipped" else None,
        assignment_ids=[5] if status == "completed" else [],
        reviews_updated=1,
    )


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(get_settings().redis_url.get_secret_value(), decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def stream(redis: Redis) -> AsyncIterator[str]:
    name = f"test:events:attempt:{uuid4().hex[:12]}"
    yield name
    await redis.delete(name, dlq_stream(name))


async def _pending(redis: Redis, stream: str) -> int:
    return int((await redis.xpending(stream, ADVISOR_GROUP))["pending"])


async def _dead(redis: Redis, stream: str) -> list[dict[str, str]]:
    return [fields for _id, fields in await redis.xrange(dlq_stream(stream))]


# -- parse ------------------------------------------------------------------------


def test_parse_attempt_event() -> None:
    event = parse_attempt_event({**FIELDS, "extra": "ignored"})
    assert event == AttemptEvent(
        attempt_id=41, user_id=7, question_id=1001, is_correct=False, context="experiment"
    )
    assert parse_attempt_event({**FIELDS, "is_correct": "1", "context": "review"}).is_correct
    assert parse_attempt_event({**FIELDS, "attempt_id": str((1 << 63) - 1)}).attempt_id


@pytest.mark.parametrize(
    "change",
    [
        {"attempt_id": None},
        {"user_id": None},
        {"question_id": None},
        {"is_correct": None},
        {"context": None},
        {"attempt_id": "0"},
        {"attempt_id": "-1"},
        {"attempt_id": "01"},
        {"attempt_id": " 1"},
        {"attempt_id": "1.0"},
        {"attempt_id": "abc"},
        {"user_id": str(1 << 63)},
        {"is_correct": "true"},
        {"is_correct": ""},
        {"context": "golden_bell"},
        {"context": "Experiment"},
    ],
)
def test_parse_attempt_event_rejects(change: dict[str, str | None]) -> None:
    fields = {**FIELDS, **change}
    with pytest.raises(InvalidAttemptEvent):
        parse_attempt_event({k: v for k, v in fields.items() if v is not None})


# -- routing ----------------------------------------------------------------------


@pytest.mark.parametrize("status", ["completed", "skipped", "failed"])
async def test_every_200_is_acked(redis: Redis, stream: str, status: str) -> None:
    seen: list[AttemptEvent] = []

    async def call(event: AttemptEvent) -> AdvisorRun:
        seen.append(event)
        return _run(status, "duplicate" if status == "skipped" else None)

    await redis.xadd(stream, FIELDS)
    [outcome] = await consume_once(redis, "w1", call=call, stream=stream)
    assert outcome.status == "done"
    assert outcome.run is not None and outcome.run.status == status
    assert seen[0].attempt_id == 41 and seen[0].user_id == 7
    assert await _pending(redis, stream) == 0
    assert await redis.xlen(dlq_stream(stream)) == 0


async def test_bad_message_goes_to_dlq_without_calling_ai(redis: Redis, stream: str) -> None:
    async def never(event: AttemptEvent) -> AdvisorRun:
        raise AssertionError("must not be called")

    await redis.xadd(stream, {**FIELDS, "is_correct": "yes"})
    await redis.xadd(stream, {"user_id": "7"})
    outcomes = await consume_once(redis, "w1", call=never, stream=stream)
    assert [o.status for o in outcomes] == ["dlq", "dlq"]
    dead = await _dead(redis, stream)
    assert dead[0]["reason"].startswith("invalid_event: is_correct")
    assert dead[0]["source_id"] == outcomes[0].message_id
    assert dead[0]["attempt_id"] == "41" and "failed_at" in dead[0]
    assert dead[1]["reason"].startswith("invalid_event: attempt_id")
    assert await _pending(redis, stream) == 0


@pytest.mark.parametrize("status", [400, 422])
async def test_4xx_request_errors_go_to_dlq_at_once(redis: Redis, stream: str, status: int) -> None:
    async def rejected(event: AttemptEvent) -> AdvisorRun:
        raise AiServiceError("bad", status=status, code="VALIDATION_FAILED")

    await redis.xadd(stream, FIELDS)
    [outcome] = await consume_once(redis, "w1", call=rejected, stream=stream)
    assert (outcome.status, outcome.reason) == ("dlq", f"http_{status} VALIDATION_FAILED")
    assert await _pending(redis, stream) == 0
    assert len(await _dead(redis, stream)) == 1


@pytest.mark.parametrize(
    "error",
    [
        AiServiceError("x", status=403, code="FORBIDDEN"),
        AiServiceError("x", status=503, code="AI_UNAVAILABLE"),
        AiServiceError("x", status=500, code="INTERNAL_ERROR"),
        AiServiceError("x", status=429, code="RATE_LIMITED"),
        AiServiceError("AI 서비스 연결 실패 (ConnectTimeout)"),
        AiServiceError("AI 서비스 응답이 JSON이 아닙니다", status=200),
        AiServiceConfigError("INTERNAL_API_TOKEN이 설정되지 않았습니다"),
        RuntimeError("unexpected client error"),
    ],
)
async def test_transient_failures_are_retried_then_dead_lettered(
    redis: Redis, stream: str, error: Exception
) -> None:
    calls = 0

    async def failing(event: AttemptEvent) -> AdvisorRun:
        nonlocal calls
        calls += 1
        raise error

    await redis.xadd(stream, FIELDS)
    passes = []
    for _ in range(5):
        outcomes = await consume_once(
            redis, "w1", call=failing, stream=stream, reclaim_idle_ms=0, max_retries=3
        )
        passes.append([o.status for o in outcomes])
    # 1 delivery + 3 retries; the failure of the 4th goes to the DLQ in the same pass
    assert passes == [["retry"], ["retry"], ["retry"], ["dlq"], []]
    assert calls == 4
    assert await _pending(redis, stream) == 0
    [dead] = await _dead(redis, stream)
    assert dead["reason"].startswith("max_retries(3): ")
    assert "unexpected client error" not in dead["reason"]  # type name / status only


async def test_retry_waits_for_idle_time_then_xautoclaim_recovers(
    redis: Redis, stream: str
) -> None:
    results: list[Exception | AdvisorRun] = [
        AiServiceError("x", status=503, code="AI_UNAVAILABLE"),
        _run(),
    ]

    async def flaky(event: AttemptEvent) -> AdvisorRun:
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    await redis.xadd(stream, FIELDS)
    [first] = await consume_once(redis, "w1", call=flaky, stream=stream)
    assert first.status == "retry"
    # Not idle long enough yet: another worker does not take it
    assert await consume_once(redis, "w2", call=flaky, stream=stream, reclaim_idle_ms=60_000) == []
    assert await _pending(redis, stream) == 1
    await asyncio.sleep(0.05)
    [second] = await consume_once(redis, "w2", call=flaky, stream=stream, reclaim_idle_ms=20)
    assert (second.status, second.message_id) == ("done", first.message_id)
    assert await _pending(redis, stream) == 0


async def test_message_of_a_killed_worker_is_dead_lettered_by_the_safety_net(
    redis: Redis, stream: str
) -> None:
    async def never(event: AttemptEvent) -> AdvisorRun:
        raise AssertionError("must not be called")

    await ensure_group(redis, stream, ADVISOR_GROUP)
    await redis.xadd(stream, FIELDS)
    await redis.xreadgroup(ADVISOR_GROUP, "w0", {stream: ">"}, count=1)
    for _ in range(3):
        await redis.xautoclaim(stream, ADVISOR_GROUP, "w0", min_idle_time=0, start_id="0-0")
    [outcome] = await consume_once(
        redis, "w1", call=never, stream=stream, reclaim_idle_ms=0, max_retries=3
    )
    assert (outcome.status, outcome.reason) == ("dlq", "max_retries(3): 4회 전달 후 실패")


async def test_trimmed_pending_message_is_acked(redis: Redis, stream: str) -> None:
    async def never(event: AttemptEvent) -> AdvisorRun:
        raise AssertionError("must not be called")

    await ensure_group(redis, stream, ADVISOR_GROUP)
    message_id = await redis.xadd(stream, FIELDS)
    await redis.xreadgroup(ADVISOR_GROUP, "w0", {stream: ">"}, count=1)
    await redis.xdel(stream, message_id)
    outcomes = await consume_once(redis, "w1", call=never, stream=stream, reclaim_idle_ms=0)
    # Redis ≥ 7 drops deleted entries from the PEL inside XAUTOCLAIM; older ones return nil
    assert all(o.status == "done" for o in outcomes)
    assert await _pending(redis, stream) == 0


async def test_one_pass_runs_messages_concurrently(redis: Redis, stream: str) -> None:
    started = 0
    all_started = asyncio.Event()

    async def call(event: AttemptEvent) -> AdvisorRun:
        nonlocal started
        started += 1
        if started == 3:
            all_started.set()
        await asyncio.wait_for(all_started.wait(), timeout=5)  # deadlocks if sequential
        return _run()

    for i in range(3):
        await redis.xadd(stream, {**FIELDS, "attempt_id": str(100 + i)})
    outcomes = await consume_once(redis, "w1", call=call, stream=stream)
    assert [o.status for o in outcomes] == ["done"] * 3
    assert await _pending(redis, stream) == 0


async def test_stopped_call_stays_pending(redis: Redis, stream: str) -> None:
    async def stopped(event: AttemptEvent) -> AdvisorRun:
        raise AiServiceStopped()

    await redis.xadd(stream, FIELDS)
    [outcome] = await consume_once(redis, "w1", call=stopped, stream=stream)
    assert outcome.status == "stopped"
    assert await _pending(redis, stream) == 1
    assert await redis.xlen(dlq_stream(stream)) == 0


# -- XTRIM and the loop -----------------------------------------------------------


async def test_trim_keeps_about_maxlen(
    redis: Redis, stream: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert TRIM_MAXLEN == 100_000
    monkeypatch.setattr(advisor_consumer, "TRIM_MAXLEN", 10)
    async with redis.pipeline(transaction=False) as pipe:
        for i in range(1_000):
            pipe.xadd(stream, {**FIELDS, "attempt_id": str(i + 1)})
        await pipe.execute()
    removed = await trim(redis, stream)
    length = await redis.xlen(stream)
    assert removed > 0 and length + removed == 1_000
    assert 10 <= length < 1_000  # approximate (`~`): whole nodes only
    # the newest entries stay
    [(_, newest)] = await redis.xrevrange(stream, count=1)
    assert newest["attempt_id"] == "1000"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


async def test_loop_processes_trims_periodically_and_stops(redis: Redis, stream: str) -> None:
    stop = asyncio.Event()
    clock = FakeClock()
    calls: list[int] = []

    async def call(event: AttemptEvent) -> AdvisorRun:
        calls.append(event.attempt_id)
        clock.now += 301  # the trim interval passes
        if len(calls) == 2:
            stop.set()
        return _run()

    await redis.xadd(stream, FIELDS)
    await redis.xadd(stream, {**FIELDS, "attempt_id": "42"})
    stats = await asyncio.wait_for(
        run_attempt_loop(
            redis,
            "w1",
            stop=stop,
            call=call,
            stream=stream,
            block_ms=100,
            trim_interval_sec=300,
            clock=clock,
        ),
        timeout=10,
    )
    assert sorted(calls) == [41, 42]
    assert (stats.messages, stats.acked) == (2, 2)
    assert stats.trims >= 1
    assert await _pending(redis, stream) == 0


async def test_stop_during_a_stuck_ai_request_ends_the_loop_quickly(
    redis: Redis, stream: str
) -> None:
    in_flight = asyncio.Event()

    async def ai(request: httpx.Request) -> httpx.Response:
        in_flight.set()
        await asyncio.sleep(60)
        raise AssertionError("not reached")

    stop = asyncio.Event()
    caller = AdvisorCaller(stop, factory=_factory(ai))
    await redis.xadd(stream, FIELDS)
    task = asyncio.create_task(
        run_attempt_loop(redis, "w1", stop=stop, call=caller, stream=stream, block_ms=100)
    )
    await asyncio.wait_for(in_flight.wait(), timeout=5)
    stop.set()
    stats = await asyncio.wait_for(task, timeout=3)
    await caller.aclose()
    assert stats.acked == 0 and stats.dead_lettered == 0
    assert await _pending(redis, stream) == 1  # retried by a later worker


# -- AdvisorCaller → AI Service -------------------------------------------------


def _factory(
    handler: Callable[[httpx.Request], Any], token: str | None = None
) -> Callable[..., AiClient]:
    secret = token or secrets.token_urlsafe(16)

    def build(**kwargs: Any) -> AiClient:
        return AiClient(
            "http://ai.internal:8001", secret, transport=httpx.MockTransport(handler), **kwargs
        )

    return build


def _ok(body: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": body})


async def test_caller_sends_internal_token_and_attempt_body() -> None:
    token = secrets.token_urlsafe(16)
    requests: list[httpx.Request] = []
    built: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _ok(
            {
                "agent_run_id": 9,
                "status": "completed",
                "reason": None,
                "assignment_ids": [3],
                "reviews_updated": 2,
                "tokens": 0,
            }
        )

    inner = _factory(handler, token)

    def factory(**kwargs: Any) -> AiClient:
        built.append(kwargs)
        return inner(**kwargs)

    caller = AdvisorCaller(asyncio.Event(), factory=factory)
    event = parse_attempt_event(FIELDS)
    run = await caller(event)
    await caller(event)  # one client for the loop's lifetime
    await caller.aclose()
    assert run == AdvisorRun(
        status="completed", reason=None, agent_run_id=9, assignment_ids=[3], reviews_updated=2
    )
    assert len(built) == 1
    assert built[0]["max_retries"] == 0  # the stream paces retries
    assert built[0]["read_timeout_sec"] == ADVISOR_READ_TIMEOUT_SEC >= 90
    assert requests[0].url.path == ADVISOR_RUN_PATH
    assert requests[0].headers["X-Internal-Token"] == token
    assert json.loads(requests[0].content) == {
        "user_id": 7,
        "trigger": "attempt",
        "attempt_id": 41,
    }


async def test_caller_makes_one_request_per_delivery() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"error": {"code": "AI_UNAVAILABLE", "message": "x"}})

    caller = AdvisorCaller(asyncio.Event(), factory=_factory(handler))
    with pytest.raises(AiServiceError) as info:
        await caller(parse_attempt_event(FIELDS))
    await caller.aclose()
    assert (info.value.status, info.value.code, calls) == (503, "AI_UNAVAILABLE", 1)


@pytest.mark.parametrize(
    "body",
    [
        {"status": "done", "assignment_ids": [], "reviews_updated": 0},
        {"status": "completed", "assignment_ids": None, "reviews_updated": 0},
        {"status": "completed", "assignment_ids": ["1"], "reviews_updated": 0},
        {"status": "skipped", "assignment_ids": [], "reviews_updated": "1"},
        {"status": "skipped", "assignment_ids": [], "reviews_updated": 0, "agent_run_id": "1"},
    ],
)
async def test_malformed_advisor_response_is_an_error(body: dict[str, Any]) -> None:
    caller = AdvisorCaller(asyncio.Event(), factory=_factory(lambda r: _ok(body)))
    with pytest.raises(AiServiceError) as info:
        await caller(parse_attempt_event(FIELDS))
    await caller.aclose()
    assert info.value.status == 200


async def test_caller_without_token_raises_config_error() -> None:
    def factory(**kwargs: Any) -> AiClient:
        return AiClient("http://ai.internal:8001", "", **kwargs)

    caller = AdvisorCaller(asyncio.Event(), factory=factory)
    with pytest.raises(AiServiceConfigError):
        await caller(parse_attempt_event(FIELDS))
    await caller.aclose()
