"""``POST /ai/v1/internal/advisor/run`` in mock mode (rule based, no LLM) — F-ADV, D44·D45."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy.exc import OperationalError
from tests.advisor_helpers import (
    RR_CONFIG,
    SJF_CONFIG,
    AdvEnv,
    advisor_env,
    agent_runs,
    assignments,
    count,
    reviews,
)

from app.advisor import guard
from app.advisor import repository as repo
from app.advisor.service import assessed_key, reviewed_key
from app.guard import quota
from campus_common.config import get_settings
from campus_common.db import get_session_factory
from campus_common.models.advisor import ReviewSchedule
from campus_common.models.ai import AgentRun
from campus_common.redis import ai_budget_key, get_redis

AI_YAML = Path(__file__).resolve().parents[3] / "docs" / "openapi" / "ai.yaml"


@pytest.fixture
async def adv(
    base_database_url: str, template_database: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AdvEnv]:
    async with advisor_env(base_database_url, template_database, monkeypatch) as env:
        yield env


def _set_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def assert_contract(body: Any) -> None:
    spec = yaml.safe_load(AI_YAML.read_text(encoding="utf-8"))
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    registry = Registry().with_resource("ai.yaml", resource)
    validator = jsonschema.Draft202012Validator(
        {"$ref": "ai.yaml#/components/schemas/AdvisorRunResponse"}, registry=registry
    )
    validator.validate(body)


def _data(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body = response.json()
    assert_contract(body)
    return body["data"]


# -- wrong answer → misconception task; correct → reviews only ---------------------------


async def test_wrong_answer_assigns_the_content_reproduction_config(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False, answer="SJF")
    data = _data(await adv.run_attempt("alice", attempt))
    assert data["status"] == "completed" and data["reason"] is None
    assert data["reviews_updated"] == 1 and data["tokens"] == 0
    [task] = await assignments(alice)
    assert data["assignment_ids"] == [task.id]
    assert task.kind == "misconception_lab" and task.status == "assigned"
    assert task.experiment_id == adv.seed.experiments["cpu"]
    assert task.misconception_id == "sjf-always-optimal"
    assert task.misconception == "SJF는 항상 평균 대기 시간이 가장 짧다"
    assert task.simulator_config == SJF_CONFIG
    assert task.reason.startswith("q1에서 'SJF'을(를) 골랐어요.")
    # due: the end (23:59:59 KST) of the 3rd service day
    local = task.due_at.astimezone(get_settings_tz())
    assert (local.hour, local.minute, local.second) == (23, 59, 59)
    assert 2 <= (local.date() - datetime.now(get_settings_tz()).date()).days <= 3

    [run] = await agent_runs(alice)
    assert data["agent_run_id"] == run.id == task.agent_run_id
    assert (run.trigger, run.status, run.tokens) == ("attempt", "completed", 0)
    assert [s["tool"] for s in run.steps] == [
        "schedule_review",
        "get_wrong_answers",
        "build_simulator_config",
        "assign_task",
    ]
    for i, step in enumerate(run.steps, start=1):
        assert set(step) == {"step", "tool", "input", "output", "tokens", "ms"}
        assert step["step"] == i and step["tokens"] == 0
    assert run.steps[-1]["output"] == {"assignment_id": task.id}
    # no question body, answer or reason text in the steps
    dumped = json.dumps(run.steps, ensure_ascii=False)
    assert "본문" not in dumped and "SJF" not in dumped and "골랐" not in dumped

    [review] = (await reviews(alice)).values()
    assert review.concept_id == adv.seed.concepts["cpu-scheduling"]
    assert (review.interval_days, review.streak) == (1, 0)
    assert await get_redis().exists(reviewed_key(attempt))
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 1


def get_settings_tz() -> Any:
    from campus_common.time import service_timezone

    return service_timezone()


async def test_correct_answer_updates_reviews_and_skips_the_task_stage(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q2", correct=True, answer="RR", hint_level=1)
    data = _data(await adv.run_attempt("alice", attempt))
    # q2 has no question_concepts → the experiment's two concepts
    assert data == {
        "agent_run_id": None,
        "status": "skipped",
        "reason": "nothing_to_do",
        "assignment_ids": [],
        "reviews_updated": 2,
        "tokens": 0,
    }
    rows = await reviews(alice)
    assert set(rows) == {adv.seed.concepts["cpu-scheduling"], adv.seed.concepts["round-robin"]}
    assert all(r.streak == 1 and r.interval_days == 1 for r in rows.values())
    assert await agent_runs(alice) == [] and await assignments(alice) == []
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 0


async def test_redelivery_updates_reviews_once_and_does_not_duplicate(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    first = _data(await adv.run_attempt("alice", attempt))
    second = _data(await adv.run_attempt("alice", attempt))
    assert first["status"] == "completed"
    assert second == {
        "agent_run_id": None,
        "status": "skipped",
        "reason": "duplicate",
        "assignment_ids": [],
        "reviews_updated": 0,
        "tokens": 0,
    }
    assert len(await assignments(alice)) == 1
    # duplicates do not use a daily run (N2)
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 1


async def test_redelivery_after_the_task_is_done_does_not_assign_again(adv: AdvEnv) -> None:
    """Same message twice → same result, even when the user finished the task in between
    (the `assigned` check alone would let a second task through)."""
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", attempt))["status"] == "completed"
    [task] = await assignments(alice)
    async with get_session_factory()() as session:
        row = await session.get(repo.AdvisorAssignment, task.id)
        assert row is not None
        row.status = "done"
        await session.commit()
    again = _data(await adv.run_attempt("alice", attempt))
    assert (again["status"], again["reason"], again["agent_run_id"]) == (
        "skipped",
        "duplicate",
        None,
    )
    assert len(await assignments(alice)) == 1
    assert await get_redis().ttl(assessed_key(attempt)) > 0
    # a new wrong attempt of the same question is a new analysis (the task was done)
    newer = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", newer))["status"] == "completed"
    assert len(await assignments(alice)) == 2


async def test_reviewed_key_lost_still_applies_once_and_old_attempts_are_dropped(
    adv: AdvEnv,
) -> None:
    alice = adv.seed.users["alice"]
    now = datetime.now(UTC)
    newer = await adv.attempt("alice", "q1", correct=True, at=now)
    older = await adv.attempt("alice", "q1", correct=False, at=now - timedelta(minutes=1))
    _data(await adv.run_attempt("alice", newer))
    await get_redis().delete(reviewed_key(newer))  # e.g. SET lost after the commit
    again = _data(await adv.run_attempt("alice", newer))
    assert again["reviews_updated"] == 0  # spaced watermark
    late = _data(await adv.run_attempt("alice", older))
    assert late["reviews_updated"] == 0  # older than the applied one
    [row] = (await reviews(alice)).values()
    assert row.streak == 1  # still the newer (correct) answer


async def test_fallback_misconception_then_duplicate_when_all_are_assigned(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    q1 = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", q1))["status"] == "completed"
    # q2 has no misconception → the first unassigned one of the experiment
    q2 = await adv.attempt("alice", "q2", correct=False)
    data = _data(await adv.run_attempt("alice", q2))
    assert data["status"] == "completed"
    by_mid = {a.misconception_id: a for a in await assignments(alice)}
    assert set(by_mid) == {"sjf-always-optimal", "rr-always-fast"}
    assert by_mid["rr-always-fast"].simulator_config == RR_CONFIG
    q2_again = await adv.attempt("alice", "q2", correct=False)
    assert _data(await adv.run_attempt("alice", q2_again))["reason"] == "duplicate"
    # a done task does not block a new one
    async with get_session_factory()() as session:
        task = await session.get(repo.AdvisorAssignment, by_mid["sjf-always-optimal"].id)
        assert task is not None
        task.status = "done"
        await session.commit()
    q1_again = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", q1_again))["status"] == "completed"


@pytest.mark.parametrize(
    ("question", "why"),
    [("cache", "cache_toggle"), ("draft", "draft experiment"), ("hash", "no misconceptions")],
)
async def test_no_task_for_cache_toggle_draft_or_no_misconceptions(
    adv: AdvEnv, question: str, why: str
) -> None:
    attempt = await adv.attempt("alice", question, correct=False)
    data = _data(await adv.run_attempt("alice", attempt))
    assert (data["status"], data["reason"], data["agent_run_id"]) == (
        "skipped",
        "nothing_to_do",
        None,
    ), why
    assert data["reviews_updated"] >= 1
    assert await assignments(adv.seed.users["alice"]) == []


# -- not_verified, 400, 403 --------------------------------------------------------------


@pytest.mark.parametrize("user", ["unverified", "gone"])
async def test_unverified_or_withdrawn_users_are_skipped_without_reviews(
    adv: AdvEnv, user: str
) -> None:
    attempt = await adv.attempt(user, "q1", correct=False)
    data = _data(await adv.run_attempt(user, attempt))
    assert (data["status"], data["reason"], data["reviews_updated"]) == (
        "skipped",
        "not_verified",
        0,
    )
    assert await reviews(adv.seed.users[user]) == {}


async def test_unknown_user_is_not_verified(adv: AdvEnv) -> None:
    data = _data(await adv.run({"user_id": 1, "trigger": "attempt", "attempt_id": 1}))
    assert data["reason"] == "not_verified"


@pytest.mark.parametrize(
    "body",
    [
        {"trigger": "attempt", "attempt_id": 1},
        {"user_id": "{alice}", "trigger": "attempt", "attempt_id": 1},
        {"user_id": 0, "trigger": "attempt"},
        {"user_id": "alice", "trigger": "attempt"},
        {"user_id": "alice", "trigger": "later"},
        {"user_id": "alice", "trigger": "attempt", "attempt_id": 1, "extra": 1},
        {"user_id": "alice", "trigger": "attempt", "attempt_id": True},
    ],
)
async def test_malformed_requests_are_400(adv: AdvEnv, body: dict[str, Any]) -> None:
    resolved = {k: adv.seed.users["alice"] if v == "alice" else v for k, v in body.items()}
    response = await adv.run(resolved)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_unknown_or_foreign_attempt_is_400(adv: AdvEnv) -> None:
    bobs = await adv.attempt("bob", "q1", correct=False)
    foreign = await adv.run_attempt("alice", bobs)
    assert foreign.status_code == 400
    missing = await adv.run_attempt("alice", adv.attempt_floor + 999)
    assert missing.status_code == 400
    assert missing.json()["error"]["details"]["errors"][0]["loc"] == ["body", "attempt_id"]
    assert await reviews(adv.seed.users["alice"]) == {}


async def test_internal_token_is_required(adv: AdvEnv) -> None:
    body = {"user_id": adv.seed.users["alice"], "trigger": "golden_bell"}
    for token in (None, "wrong-value"):
        response = await adv.run(body, token=token)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"
    # the token is checked before the body
    assert (await adv.run({"bad": 1}, token=None)).status_code == 403


async def test_golden_bell_trigger_does_nothing(adv: AdvEnv) -> None:
    data = _data(
        await adv.run({"user_id": adv.seed.users["alice"], "trigger": "golden_bell", "event_id": 3})
    )
    assert (data["status"], data["reason"]) == ("skipped", "nothing_to_do")


# -- daily limit, budget (H6: reviews are still updated) ----------------------------------


async def test_daily_limit_skips_the_task_but_still_updates_reviews(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_env(monkeypatch, ADVISOR_USER_DAILY_RUNS="1")
    alice = adv.seed.users["alice"]
    first = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", first))["status"] == "completed"
    second = await adv.attempt("alice", "q3", correct=False, answer=True)
    data = _data(await adv.run_attempt("alice", second))
    assert (data["status"], data["reason"], data["agent_run_id"]) == (
        "skipped",
        "daily_limit",
        None,
    )
    assert data["reviews_updated"] == 2  # q3 → the experiment's two concepts
    assert len(await assignments(alice)) == 1
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 1
    # a duplicate is answered as such, not as daily_limit (it never takes a run)
    third = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", third))["reason"] == "duplicate"


@pytest.mark.parametrize(
    "env",
    [{"AI_DAILY_BUDGET_TOKENS": "0"}, {"LLM_MOCK_SCENARIO": "budget_exceeded"}],
)
async def test_budget_exceeded_skips_the_task_but_still_updates_reviews(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch, env: dict[str, str]
) -> None:
    _set_env(monkeypatch, **env)
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    data = _data(await adv.run_attempt("alice", attempt))
    assert (data["status"], data["reason"], data["reviews_updated"]) == (
        "skipped",
        "budget_exceeded",
        1,
    )
    assert data["agent_run_id"] is None and await assignments(alice) == []
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 0  # never taken (N2)


async def test_mock_reserves_no_budget_tokens(adv: AdvEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, AI_DAILY_BUDGET_TOKENS="100")
    attempt = await adv.attempt("alice", "q1", correct=False)
    assert _data(await adv.run_attempt("alice", attempt))["status"] == "completed"
    assert await get_redis().get(ai_budget_key(adv.day)) in (None, "0")


# -- concurrency, failures ----------------------------------------------------------------


async def test_concurrent_runs_create_one_task(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    a1 = await adv.attempt("alice", "q1", correct=False)
    a2 = await adv.attempt("alice", "q1", correct=False)
    results = await asyncio.gather(
        adv.run_attempt("alice", a1),
        adv.run_attempt("alice", a2),
        adv.run_attempt("alice", a1),
    )
    statuses = sorted(_data(r)["status"] for r in results)
    assert statuses.count("completed") == 1
    assert len(await assignments(alice)) == 1
    # one review update per attempt (a1 delivered twice)
    assert sum(_data(r)["reviews_updated"] for r in results) == 2


async def test_invalid_content_config_is_a_permanent_failure(adv: AdvEnv) -> None:
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "broken", correct=False)
    data = _data(await adv.run_attempt("alice", attempt))
    assert (data["status"], data["reason"], data["assignment_ids"]) == ("failed", None, [])
    [run] = await agent_runs(alice)
    assert data["agent_run_id"] == run.id and run.status == "failed"
    assert run.steps[-1]["tool"] == "build_simulator_config"
    assert run.steps[-1]["output"] == {"valid": False, "errors": 1}
    assert await assignments(alice) == []
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 1  # it ran


async def test_transient_failure_is_503_and_the_retry_does_not_repeat_reviews(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = adv.seed.users["alice"]
    _set_env(monkeypatch, LLM_MOCK_SCENARIO="error")
    attempt = await adv.attempt("alice", "q1", correct=False)
    response = await adv.run_attempt("alice", attempt)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert await count(ReviewSchedule, ReviewSchedule.user_id == alice) == 1
    assert await count(AgentRun, AgentRun.user_id == alice) == 0
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 0  # given back

    _set_env(monkeypatch, LLM_MOCK_SCENARIO="ok")
    data = _data(await adv.run_attempt("alice", attempt))
    assert (data["status"], data["reviews_updated"]) == ("completed", 0)
    [row] = (await reviews(alice)).values()
    assert row.ease == 2.3  # the wrong answer applied once (2.5 − 0.2)


async def test_db_error_is_503(adv: AdvEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = AsyncMock(side_effect=OperationalError("SELECT", {"p": "secret"}, OSError("down")))
    monkeypatch.setattr(repo, "get_user", broken)
    response = await adv.run({"user_id": adv.seed.users["alice"], "trigger": "schedule"})
    assert response.status_code == 503
    assert "secret" not in response.text


# -- trigger=schedule ---------------------------------------------------------------------


async def _due(adv: AdvEnv, user: str, concept: str, at: datetime) -> None:
    async with get_session_factory()() as session:
        session.add(
            ReviewSchedule(
                user_id=adv.seed.users[user],
                concept_id=adv.seed.concepts[concept],
                next_review_at=at,
                interval_days=1,
                ease=2.5,
                streak=1,
            )
        )
        await session.commit()


async def test_schedule_creates_one_review_task_for_the_earliest_due_concept(
    adv: AdvEnv,
) -> None:
    bob = adv.seed.users["bob"]
    now = datetime.now(UTC)
    await _due(adv, "bob", "hashing", now - timedelta(days=2))
    await _due(adv, "bob", "cpu-scheduling", now - timedelta(days=1))
    await _due(adv, "bob", "round-robin", now + timedelta(days=5))  # not due
    body = {"user_id": bob, "trigger": "schedule"}
    data = _data(await adv.run(body))
    assert (data["status"], data["reviews_updated"]) == ("completed", 0)
    [task] = await assignments(bob)
    assert data["assignment_ids"] == [task.id]
    assert (task.kind, task.misconception_id, task.misconception) == ("review", None, None)
    assert task.experiment_id == adv.seed.experiments["hash"]
    assert (
        task.reason
        == "오늘은 'hashing' 복습 차례예요. 실험을 다시 돌려 보고 확인 문제를 풀어 봐요."
    )
    local = task.due_at.astimezone(get_settings_tz())
    assert local.date() == datetime.now(get_settings_tz()).date()
    assert (local.hour, local.minute, local.second) == (23, 59, 59)
    [run] = await agent_runs(bob)
    assert run.trigger == "schedule" and run.status == "completed"
    assert [s["tool"] for s in run.steps] == [
        "get_learning_history",
        "search_experiments",
        "build_simulator_config",
        "assign_task",
    ]
    # a second call the same day (daily job retry): one open review task per user
    second = _data(await adv.run(body))
    assert (second["status"], second["reason"], second["agent_run_id"]) == (
        "skipped",
        "duplicate",
        None,
    )
    # once it is no longer assigned (done / expired by the job), the next run makes a new one
    async with get_session_factory()() as session:
        row = await session.get(repo.AdvisorAssignment, task.id)
        assert row is not None
        row.status = "expired"
        await session.commit()
    third = _data(await adv.run(body))
    assert third["status"] == "completed"
    assert len(await assignments(bob)) == 2


async def test_schedule_with_nothing_due(adv: AdvEnv) -> None:
    bob = adv.seed.users["bob"]
    await _due(adv, "bob", "round-robin", datetime.now(UTC) + timedelta(days=3))
    data = _data(await adv.run({"user_id": bob, "trigger": "schedule"}))
    assert (data["status"], data["reason"], data["agent_run_id"]) == (
        "skipped",
        "nothing_to_do",
        None,
    )
    unverified = adv.seed.users["unverified"]
    data = _data(await adv.run({"user_id": unverified, "trigger": "schedule"}))
    assert data["reason"] == "not_verified"


async def test_daily_runs_counter_key(adv: AdvEnv) -> None:
    redis = get_redis()
    assert guard.advisor_runs_key(42, adv.day) == f"advisor:runs:42:{adv.day:%Y%m%d}"
    assert await guard.take_daily_run(redis, 42, 1, adv.day)
    assert not await guard.take_daily_run(redis, 42, 1, adv.day)
    assert not await guard.take_daily_run(redis, 42, 0, adv.day)
    await guard.refund_daily_run(redis, 42, adv.day)
    await guard.refund_daily_run(redis, 42, adv.day)
    assert await guard.daily_runs(redis, 42, adv.day) == 0
    assert 0 < await redis.ttl(guard.advisor_runs_key(42, adv.day)) <= guard.ADVISOR_RUNS_TTL_SEC
    assert quota.today() == adv.day
