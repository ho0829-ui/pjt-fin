"""Who may use the TA and what a request may contain (04-api.md §0·§2, 06-ai.md 공통)."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from typing import Any

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from tests.ta_helpers import (
    CHAT,
    CPU_CONFIG,
    USAGE,
    TaEnv,
    access_token,
    bearer,
    create_user,
    fetch_all,
)

from app import deps
from campus_common.db import get_session_factory
from campus_common.redis import get_redis, guest_key

OK_BODY: dict[str, Any] = {
    "experiment_slug": "cpu-scheduling",
    "message": "RR이 왜 느려?",
    "hint_level": 1,
}
CONVERSATION = "/ai/v1/ta/conversations/00000000-0000-4000-8000-000000000000"


async def _guest_token(env: TaEnv) -> str:
    token = secrets.token_urlsafe(32)
    await get_redis().hset(guest_key(token), mapping={"guest_id": "g", "nickname": "손님"})
    await get_redis().expire(guest_key(token), 600)
    env.guest_tokens.append(token)
    return token


def _code(response: Any) -> str:
    return response.json()["error"]["code"]


@pytest.mark.parametrize(
    ("method", "path"), [("POST", CHAT), ("GET", USAGE), ("GET", CONVERSATION)]
)
async def test_anonymous_is_401(ta_env: TaEnv, method: str, path: str) -> None:
    response = await ta_env.client.request(method, path, json=OK_BODY)
    assert response.status_code == 401
    assert _code(response) == "AUTH_REQUIRED"


@pytest.mark.parametrize(
    ("method", "path"), [("POST", CHAT), ("GET", USAGE), ("GET", CONVERSATION)]
)
async def test_guest_bearer_is_403_guest_not_allowed(ta_env: TaEnv, method: str, path: str) -> None:
    token = await _guest_token(ta_env)
    response = await ta_env.client.request(method, path, json=OK_BODY, headers=bearer(token))
    assert response.status_code == 403
    assert _code(response) == "GUEST_NOT_ALLOWED"


async def test_expired_guest_token_is_a_plain_invalid_token(ta_env: TaEnv) -> None:
    response = await ta_env.client.post(
        CHAT, json=OK_BODY, headers=bearer(secrets.token_urlsafe(32))
    )
    assert response.status_code == 401
    assert _code(response) == "AUTH_REQUIRED"


async def test_expired_access_token_is_401_expired(ta_env: TaEnv) -> None:
    user_id, _ = await create_user()
    token = access_token(user_id, ttl=timedelta(minutes=-5))
    response = await ta_env.client.post(CHAT, json=OK_BODY, headers=bearer(token))
    assert response.status_code == 401
    assert _code(response) == "AUTH_TOKEN_EXPIRED"


async def test_unverified_email_is_403_for_chat_but_may_read_usage(ta_env: TaEnv) -> None:
    _, token = await create_user(verified=False)
    response = await ta_env.client.post(CHAT, json=OK_BODY, headers=bearer(token))
    assert response.status_code == 403
    assert _code(response) == "EMAIL_NOT_VERIFIED"
    assert (await ta_env.client.get(USAGE, headers=bearer(token))).status_code == 200


BIG_STATE = {"type": "cpu_scheduler", "config": CPU_CONFIG, "t": 0, "log": "가" * 1400}


@pytest.mark.parametrize(
    ("patch", "loc_tail"),
    [
        ({"message": "   "}, "message"),
        ({"message": "가" * 2001}, "message"),
        ({"message": "RR이\x00 왜 느려?"}, "message"),
        ({"hint_level": 0}, "hint_level"),
        ({"hint_level": 4}, "hint_level"),
        ({"hint_level": "1"}, "hint_level"),
        ({"experiment_slug": "CPU Scheduling"}, "experiment_slug"),
        ({"conversation_id": "not-a-uuid"}, "conversation_id"),
        ({"surprise": True}, "surprise"),
        ({"simulator_state": {"config": {}}}, "simulator_state"),
        ({"simulator_state": {"type": "quantum_computer"}}, "simulator_state"),
        ({"simulator_state": {"type": "cpu_scheduler", "t": -1}}, "simulator_state"),
        ({"simulator_state": {"type": "cpu_scheduler", "step": -1}}, "simulator_state"),
        ({"simulator_state": {"type": "cpu_scheduler", "step": True}}, "simulator_state"),
        ({"simulator_state": {"type": "cpu_scheduler", "step": 1.5}}, "simulator_state"),
        ({"simulator_state": BIG_STATE}, "simulator_state"),
        ({"simulator_state": {"type": "url_journey"}}, "type"),
        ({"experiment_slug": None, "simulator_state": {"type": "panel"}}, "simulator_state"),
    ],
)
async def test_invalid_requests_are_400(
    ta_env: TaEnv, patch: dict[str, Any], loc_tail: str
) -> None:
    user_id, token = await create_user()
    response = await ta_env.client.post(CHAT, json={**OK_BODY, **patch}, headers=bearer(token))
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert any(e["loc"][-1] == loc_tail for e in error["details"]["errors"]), error
    assert await fetch_all("SELECT id FROM ta_messages WHERE user_id = :u", u=user_id) == []


async def test_state_of_exactly_4kb_is_accepted(ta_env: TaEnv) -> None:
    _, token = await create_user()
    base = {"type": "cpu_scheduler", "t": 1, "log": ""}
    from app.ta.schemas import state_size_bytes

    base["log"] = "a" * (4096 - state_size_bytes(base))
    assert state_size_bytes(base) == 4096
    response = await ta_env.client.post(
        CHAT, json={**OK_BODY, "simulator_state": base}, headers=bearer(token)
    )
    assert response.status_code == 200


@pytest.mark.parametrize("slug", ["old-draft", "no-such-experiment"])
async def test_draft_or_unknown_experiment_is_404(ta_env: TaEnv, slug: str) -> None:
    _, token = await create_user()
    response = await ta_env.client.post(
        CHAT, json={**OK_BODY, "experiment_slug": slug}, headers=bearer(token)
    )
    assert response.status_code == 404
    assert _code(response) == "NOT_FOUND"


async def test_db_errors_do_not_echo_bound_values(ta_env: TaEnv) -> None:
    """Review #4: user text bound into a failing statement must not reach error logs."""
    marker = "학습자 질문 본문 표식"
    async with get_session_factory()() as session:
        with pytest.raises(DBAPIError) as caught:
            await session.execute(text("SELECT CAST(:v AS text)"), {"v": f"{marker}\x00"})
    assert marker not in str(caught.value)
    assert "hide_parameters" in str(caught.value)


class _DownRedis:
    async def exists(self, *keys: str) -> int:
        raise RedisConnectionError("redis is down")


@pytest.mark.parametrize(("method", "path"), [("GET", CONVERSATION), ("GET", USAGE)])
async def test_guest_check_is_skipped_when_redis_is_down(
    ta_env: TaEnv,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    method: str,
    path: str,
) -> None:
    """Review follow-up #3: a dot-less bearer is then just an invalid token (401)."""
    monkeypatch.setattr(deps, "get_redis", lambda: _DownRedis())
    with caplog.at_level(logging.WARNING, logger="app.deps"):
        response = await ta_env.client.request(
            method, path, headers=bearer(secrets.token_urlsafe(32))
        )
    assert response.status_code == 401
    assert _code(response) == "AUTH_REQUIRED"
    assert "guest check skipped" in caplog.text
