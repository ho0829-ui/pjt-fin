"""Advisor live mode (``LLM_MODE=live``) with a scripted fake LLM — no real key, no network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest
from tests.advisor_helpers import CPU_BASE, SJF_CONFIG, AdvEnv, advisor_env, agent_runs, assignments

from app.advisor import guard, live
from app.advisor import service as advisor_service
from app.llm.client import ChatMessage, ChatResult, LLMUnavailableError
from campus_common.config import get_settings
from campus_common.redis import ai_budget_key, get_redis

TOKENS_IN, TOKENS_OUT = 100, 20
PER_CALL = TOKENS_IN + TOKENS_OUT


def call(tool: str, **args: Any) -> str:
    return json.dumps({"tool": tool, "args": args}, ensure_ascii=False)


class FakeLLM:
    """Replays ``script``: a str is the reply text, an exception is raised, a float sleeps."""

    mode = "live"
    embed_model = "fake-embed"
    embed_dim = 1536

    def __init__(self, script: Sequence[Any]) -> None:
        self.script = list(script)
        self.calls: list[list[ChatMessage]] = []
        self.max_tokens: list[int | None] = []
        self.closed = False

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> ChatResult:
        self.calls.append(list(messages))
        self.max_tokens.append(max_tokens)
        item = self.script.pop(0) if self.script else "not json"
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, float):
            await asyncio.sleep(item)
            item = call("get_wrong_answers")
        return ChatResult(text=item, tokens_in=TOKENS_IN, tokens_out=TOKENS_OUT, model="fake")

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture
async def adv(
    base_database_url: str, template_database: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AdvEnv]:
    async with advisor_env(
        base_database_url,
        template_database,
        monkeypatch,
        LLM_MODE="live",
        AI_DAILY_BUDGET_TOKENS="1000000",
    ) as env:
        yield env


def use(monkeypatch: pytest.MonkeyPatch, fake: FakeLLM) -> FakeLLM:
    monkeypatch.setattr(advisor_service, "get_llm_client", lambda _settings: fake)
    return fake


async def _budget(adv: AdvEnv) -> int:
    value = await get_redis().get(ai_budget_key(adv.day))
    return int(value) if value else 0


async def test_live_loop_builds_validates_and_assigns(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = {
        "algorithm": "SJF",
        "processes": [
            {"id": "P1", "arrival": 0, "burst": 10},
            {"id": "P2", "arrival": 2, "burst": 2},
        ],
    }
    fake = use(
        monkeypatch,
        FakeLLM(
            [
                call("get_wrong_answers"),
                call(
                    "build_simulator_config", misconception_id="sjf-always-optimal", config=override
                ),
                call(
                    "assign_task",
                    misconception_id="sjf-always-optimal",
                    reason="  긴 작업이 먼저 오면\n어떻게 되는지 봐요.  ",
                ),
            ]
        ),
    )
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    response = await adv.run_attempt("alice", attempt)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert (data["status"], data["tokens"], data["reviews_updated"]) == (
        "completed",
        3 * PER_CALL,
        1,
    )
    [task] = await assignments(alice)
    assert task.simulator_config == {**CPU_BASE, **override}
    assert task.reason == "긴 작업이 먼저 오면 어떻게 되는지 봐요."
    assert task.misconception == "SJF는 항상 평균 대기 시간이 가장 짧다"  # content text, not LLM's
    [run] = await agent_runs(alice)
    assert run.tokens == 3 * PER_CALL
    assert [(s["tool"], s["tokens"]) for s in run.steps] == [
        ("schedule_review", 0),
        ("get_wrong_answers", 0),  # the server's estimate (same step in mock)
        ("get_wrong_answers", PER_CALL),
        ("build_simulator_config", PER_CALL),
        ("assign_task", PER_CALL),
    ]
    assert run.steps[3]["output"]["valid"] is True
    assert "긴 작업" not in json.dumps(run.steps, ensure_ascii=False)  # no generated text
    # budget: reserved up front, settled to the real tokens
    assert await _budget(adv) == 3 * PER_CALL
    assert fake.closed and fake.max_tokens == [live.STEP_MAX_TOKENS] * 3
    # prompt: data in a nonce zone, the tool result fed back as data
    system, task_msg = fake.calls[0][0]["content"], fake.calls[0][1]["content"]
    assert "<<자료-" in system and task_msg.startswith("<<자료-")
    assert "sjf-always-optimal" in task_msg and "config_schema" in task_msg
    assert fake.calls[1][-1]["content"].startswith("<<도구결과-")


async def test_invalid_llm_config_falls_back_to_the_content_config(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(
        monkeypatch,
        FakeLLM(
            [
                call(
                    "build_simulator_config",
                    misconception_id="sjf-always-optimal",
                    config={"quantum": 99},
                ),
                call("assign_task", misconception_id="sjf-always-optimal", reason=""),
            ]
        ),
    )
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    data = (await adv.run_attempt("alice", attempt)).json()["data"]
    assert data["status"] == "completed"
    [task] = await assignments(alice)
    assert task.simulator_config == SJF_CONFIG
    assert task.reason.startswith("q1에서")  # empty reason → rule text
    [run] = await agent_runs(alice)
    tools = [(s["tool"], s["input"].get("source") or s["output"].get("source")) for s in run.steps]
    assert tools == [
        ("schedule_review", None),
        ("get_wrong_answers", None),
        ("build_simulator_config", "llm"),
        ("build_simulator_config", "content"),
        ("assign_task", None),
    ]
    assert run.steps[2]["output"]["valid"] is False and run.steps[3]["output"]["valid"] is True


async def test_unknown_tools_and_misconceptions_cost_a_step_then_succeed(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(
        monkeypatch,
        FakeLLM(
            [
                "음, 생각해 볼게요",
                call("rm_rf"),
                call("assign_task", misconception_id="no-such-id", reason="x"),
                call("get_prerequisites"),
                call("assign_task", misconception_id="rr-always-fast", reason="퀀텀을 줄여 봐요"),
            ]
        ),
    )
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q2", correct=False)
    data = (await adv.run_attempt("alice", attempt)).json()["data"]
    assert data["status"] == "completed" and data["tokens"] == 5 * PER_CALL
    [task] = await assignments(alice)
    assert task.misconception_id == "rr-always-fast"
    [run] = await agent_runs(alice)
    assert [s["tool"] for s in run.steps][2:6] == [
        "invalid_reply",
        "invalid_reply",
        "assign_task",
        "get_prerequisites",
    ]


async def test_exhausted_loop_is_a_permanent_failure(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeLLM([call("get_learning_history")] + ["?"] * 10))
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    response = await adv.run_attempt("alice", attempt)
    data = response.json()["data"]
    assert (data["status"], data["reason"], data["assignment_ids"]) == ("failed", None, [])
    assert data["tokens"] == live.MAX_STEPS * PER_CALL
    [run] = await agent_runs(alice)
    assert run.status == "failed" and data["agent_run_id"] == run.id
    assert [s["tool"] for s in run.steps] == (
        ["schedule_review", "get_wrong_answers", "get_learning_history"]
        + ["invalid_reply"] * 4
        + ["assign_task"]
    )
    assert run.steps[-1]["output"] == {"exhausted": True}
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 1
    assert await _budget(adv) == live.MAX_STEPS * PER_CALL


@pytest.mark.parametrize("failure", ["timeout", "unavailable"])
async def test_llm_timeout_or_outage_is_503_and_gives_back_run_and_budget(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    monkeypatch.setattr(live, "STEP_TIMEOUT_SEC", 0.05)
    first = 1.0 if failure == "timeout" else LLMUnavailableError()
    fake = use(monkeypatch, FakeLLM([call("get_wrong_answers"), first]))
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    response = await adv.run_attempt("alice", attempt)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert fake.closed
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 0
    assert await _budget(adv) == PER_CALL  # the call that did answer still counts
    assert await agent_runs(alice) == [] and await assignments(alice) == []
    # the Worker's retry: reviews are not applied again
    use(monkeypatch, FakeLLM([call("assign_task", misconception_id="sjf-always-optimal")]))
    retry = (await adv.run_attempt("alice", attempt)).json()["data"]
    assert (retry["status"], retry["reviews_updated"]) == ("completed", 0)


async def test_live_budget_exceeded_never_calls_the_llm(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10")
    get_settings.cache_clear()
    await get_redis().set(ai_budget_key(adv.day), "10")
    fake = use(monkeypatch, FakeLLM([]))
    alice = adv.seed.users["alice"]
    attempt = await adv.attempt("alice", "q1", correct=False)
    data = (await adv.run_attempt("alice", attempt)).json()["data"]
    assert (data["status"], data["reason"], data["reviews_updated"]) == (
        "skipped",
        "budget_exceeded",
        1,
    )
    assert fake.calls == [] and fake.closed
    assert await guard.daily_runs(get_redis(), alice, adv.day) == 0


async def test_live_daily_limit_gives_the_reservation_back(
    adv: AdvEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ADVISOR_USER_DAILY_RUNS", "1")
    get_settings.cache_clear()
    alice = adv.seed.users["alice"]
    await guard.take_daily_run(get_redis(), alice, 1, adv.day)
    fake = use(monkeypatch, FakeLLM([]))
    attempt = await adv.attempt("alice", "q1", correct=False)
    data = (await adv.run_attempt("alice", attempt)).json()["data"]
    assert data["reason"] == "daily_limit" and fake.calls == []
    assert await _budget(adv) == 0


async def test_missing_live_settings_is_503(adv: AdvEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBED_MODEL"):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    attempt = await adv.attempt("alice", "q1", correct=False)
    response = await adv.run_attempt("alice", attempt)
    assert response.status_code == 503
    assert "LLM_" not in response.text
    # the review update happened first (H6) and is not repeated on retry
    assert (await adv.run_attempt("alice", attempt)).status_code == 503
    assert await guard.daily_runs(get_redis(), adv.seed.users["alice"], adv.day) == 0
