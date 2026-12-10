"""Cost and traffic guards: per-minute, daily 30, global budget, semantic cache, /me/usage."""

from __future__ import annotations

from typing import Any

import pytest
from tests.ta_helpers import (
    CHAT,
    CPU_CONFIG,
    Q1_HINTS,
    USAGE,
    TaEnv,
    answer_text,
    bearer,
    create_user,
    execute_sql,
    fetch_all,
    parse_sse,
)

from app.guard import quota, semcache
from app.llm.client import estimate_tokens
from campus_common.config import get_settings
from campus_common.redis import ai_budget_key, get_redis

QUESTION = "RR이랑 SJF 중에 평균 대기 시간이 더 짧은 건 뭐야?"


def _set(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


async def _chat(env: TaEnv, token: str, **body: Any) -> Any:
    payload = {"experiment_slug": "cpu-scheduling", "message": QUESTION, "hint_level": 1}
    payload.update(body)
    return await env.client.post(CHAT, json=payload, headers=bearer(token))


async def _usage(env: TaEnv, token: str) -> dict[str, Any]:
    response = await env.client.get(USAGE, headers=bearer(token))
    assert response.status_code == 200
    return response.json()["data"]


BUDGET_ERROR = ("error", {"code": "AI_BUDGET_EXCEEDED", "fallback_hint": Q1_HINTS[0]})


async def test_daily_limit_refuses_with_static_hint_and_no_meta(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_USER_DAILY_LIMIT="2")
    user_id, token = await create_user()
    for _ in range(2):
        assert parse_sse((await _chat(ta_env, token)).text)[-1][0] == "done"

    response = await _chat(ta_env, token)
    assert response.status_code == 200
    assert parse_sse(response.text) == [BUDGET_ERROR]
    usage = await _usage(ta_env, token)
    assert usage["used_today"] == 2 and usage["remaining"] == 0 and usage["daily_limit"] == 2
    rows = await fetch_all("SELECT role FROM ta_messages WHERE user_id = :u", u=user_id)
    assert len(rows) == 4  # the refused question is not recorded


async def test_daily_limit_zero_refuses_everything(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_USER_DAILY_LIMIT="0")
    _, token = await create_user()
    assert parse_sse((await _chat(ta_env, token)).text) == [BUDGET_ERROR]
    usage = await _usage(ta_env, token)
    assert (usage["used_today"], usage["daily_limit"], usage["remaining"]) == (0, 0, 0)


async def test_global_budget_exceeded_refunds_the_question(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_DAILY_BUDGET_TOKENS="500")
    _, token = await create_user()
    assert (await _usage(ta_env, token))["budget_exceeded"] is False
    await get_redis().set(ai_budget_key(quota.today()), 500)

    events = parse_sse((await _chat(ta_env, token, hint_level=2)).text)
    assert events == [("error", {"code": "AI_BUDGET_EXCEEDED", "fallback_hint": Q1_HINTS[1]})]
    usage = await _usage(ta_env, token)
    assert usage["used_today"] == 0 and usage["budget_exceeded"] is True


async def test_budget_counts_real_tokens_after_the_answer(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_DAILY_BUDGET_TOKENS="1000000")
    _, token = await create_user()
    events = parse_sse((await _chat(ta_env, token)).text)
    done = dict(events)["done"]
    embed_tokens = estimate_tokens(semcache.normalize_question(QUESTION))
    expected = done["tokens_in"] + done["tokens_out"] + embed_tokens
    assert int(await get_redis().get(ai_budget_key(quota.today()))) == expected


async def test_mock_budget_scenario_looks_like_an_exhausted_budget(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, LLM_MOCK_SCENARIO="budget_exceeded")
    _, token = await create_user()
    assert parse_sse((await _chat(ta_env, token)).text) == [BUDGET_ERROR]
    usage = await _usage(ta_env, token)
    assert usage["budget_exceeded"] is True and usage["used_today"] == 0


async def test_llm_failure_after_meta_refunds_and_keeps_no_answer(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, LLM_MOCK_SCENARIO="error")
    user_id, token = await create_user()
    events = parse_sse((await _chat(ta_env, token, hint_level=3)).text)
    assert [n for n, _ in events] == ["meta", "error"]
    assert events[1][1] == {"code": "AI_UNAVAILABLE", "fallback_hint": Q1_HINTS[2]}
    assert (await _usage(ta_env, token))["used_today"] == 0
    rows = await fetch_all("SELECT role FROM ta_messages WHERE user_id = :u", u=user_id)
    assert [r.role for r in rows] == ["user"]


async def test_no_fallback_hint_without_experiment(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, LLM_MOCK_SCENARIO="error")
    _, token = await create_user()
    events = parse_sse((await _chat(ta_env, token, experiment_slug=None)).text)
    assert events[-1] == ("error", {"code": "AI_UNAVAILABLE", "fallback_hint": None})


async def test_per_minute_limit_is_429_rate_limited(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_USER_RPM="1")
    _, token = await create_user()
    first = await _chat(ta_env, token)
    assert first.status_code == 200 and first.headers["x-ratelimit-remaining"] == "0"
    second = await _chat(ta_env, token)
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "RATE_LIMITED"
    assert int(second.headers["retry-after"]) >= 1
    assert (await _usage(ta_env, token))["used_today"] == 1


async def test_missing_live_settings_is_503_before_counting(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, LLM_MODE="live", LLM_BASE_URL="", LLM_API_KEY="", LLM_MODEL="")
    _, token = await create_user()
    response = await _chat(ta_env, token)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    _set(monkeypatch, LLM_MODE="mock")
    assert (await _usage(ta_env, token))["used_today"] == 0


async def test_me_usage_values(ta_env: TaEnv) -> None:
    _, token = await create_user()
    for level in (1, 2):
        await _chat(ta_env, token, hint_level=level)
    usage = await _usage(ta_env, token)
    assert usage == {
        "service_date": quota.today().isoformat(),
        "used_today": 2,
        "daily_limit": 30,
        "remaining": 28,
        "ai_mode": "mock",
        "budget_exceeded": False,
    }


# --- semantic cache ---------------------------------------------------------------------


async def _cache_rows() -> list[Any]:
    return await fetch_all(
        "SELECT hint_level, embed_model, hit_count, question FROM ta_semcache ORDER BY id"
    )


async def test_cache_hit_on_same_question_and_counts_as_usage(ta_env: TaEnv) -> None:
    user_id, token = await create_user()
    first = parse_sse((await _chat(ta_env, token)).text)
    assert first[0][1]["cache_hit"] is False
    assert [(r.hint_level, r.embed_model, r.hit_count) for r in await _cache_rows()] == [
        (1, "mock", 0)
    ]

    other_id, other_token = await create_user()
    second = parse_sse((await _chat(ta_env, other_token, message=f"  {QUESTION} ")).text)
    assert second[0][1]["cache_hit"] is True
    assert answer_text(second) == answer_text(first)
    assert dict(second)["sources"] == dict(first)["sources"]
    assert all(list(s) == ["experiment_slug", "heading"] for s in dict(second)["sources"])
    assert dict(second)["done"] == {"tokens_in": 0, "tokens_out": 0}
    assert (await _cache_rows())[0].hit_count == 1
    assert (await _usage(ta_env, other_token))["used_today"] == 1
    rows = await fetch_all(
        "SELECT role, cache_hit, tokens_in, tokens_out FROM ta_messages "
        "WHERE user_id = :u ORDER BY id",
        u=other_id,
    )
    assert [(r.role, r.cache_hit, r.tokens_in, r.tokens_out) for r in rows] == [
        ("user", False, 0, 0),
        ("assistant", True, 0, 0),
    ]


async def test_cache_misses_on_other_level_model_or_content_change(ta_env: TaEnv) -> None:
    _, token = await create_user()
    await _chat(ta_env, token)
    # Different hint level → miss (and stored separately).
    assert parse_sse((await _chat(ta_env, token, hint_level=2)).text)[0][1]["cache_hit"] is False
    # Different embed_model (e.g. after switching to live) → miss.
    await execute_sql("UPDATE ta_semcache SET embed_model = 'text-embedding-old'")
    assert parse_sse((await _chat(ta_env, token)).text)[0][1]["cache_hit"] is False
    assert parse_sse((await _chat(ta_env, token)).text)[0][1]["cache_hit"] is True
    # The experiment changed after the entry was stored → miss.
    await execute_sql(
        "UPDATE experiments SET updated_at = now() + interval '1 minute' "
        "WHERE slug = 'cpu-scheduling'"
    )
    assert parse_sse((await _chat(ta_env, token)).text)[0][1]["cache_hit"] is False


@pytest.mark.parametrize(
    ("state", "eligible"),
    [
        (None, True),
        ({"type": "cpu_scheduler", "config": CPU_CONFIG}, True),
        ({"type": "cpu_scheduler", "config": dict(reversed(CPU_CONFIG.items())), "t": 0}, True),
        ({"type": "cpu_scheduler", "config": CPU_CONFIG, "t": 3}, False),
        ({"type": "cpu_scheduler", "config": CPU_CONFIG, "step": 2}, False),
        ({"type": "cpu_scheduler", "config": {**CPU_CONFIG, "algorithm": "RR"}}, False),
        ({"type": "cpu_scheduler"}, False),
    ],
)
async def test_cache_only_for_default_screen(
    ta_env: TaEnv, state: dict[str, Any] | None, eligible: bool
) -> None:
    _, token = await create_user()
    await _chat(ta_env, token, simulator_state=state)
    assert len(await _cache_rows()) == (1 if eligible else 0)


async def test_follow_up_questions_skip_the_cache(ta_env: TaEnv) -> None:
    _, token = await create_user()
    first = parse_sse((await _chat(ta_env, token)).text)
    conversation_id = first[0][1]["conversation_id"]
    follow = parse_sse((await _chat(ta_env, token, conversation_id=conversation_id)).text)
    assert follow[0][1] == {"conversation_id": conversation_id, "cache_hit": False}
    assert len(await _cache_rows()) == 1


def test_is_cache_eligible_rules() -> None:
    kwargs = {"has_experiment": True, "first_question": True, "default_config": {"a": 1}}
    assert semcache.is_cache_eligible(simulator_state=None, **kwargs)
    assert not semcache.is_cache_eligible(
        simulator_state=None, **{**kwargs, "has_experiment": False}
    )
    assert not semcache.is_cache_eligible(
        simulator_state=None, **{**kwargs, "first_question": False}
    )
    assert not semcache.is_cache_eligible(
        simulator_state={"type": "panel", "config": {"a": 1}, "t": True}, **kwargs
    )
