import hashlib
from datetime import UTC, datetime

import pytest

from campus_common import get_settings
from campus_common import redis as rkeys


def test_redis_key_helpers_and_ttls() -> None:
    assert rkeys.auth_refresh_key("sid-1") == "auth:refresh:sid-1"
    assert rkeys.auth_sessions_key(42) == "auth:sessions:42"
    assert rkeys.auth_oauth_key("st-1") == "auth:oauth:st-1"
    tok_digest = hashlib.sha256(b"tok-1").hexdigest()
    assert rkeys.token_digest("tok-1") == tok_digest
    assert rkeys.auth_verify_key("tok-1") == f"auth:verify:{tok_digest}"
    assert rkeys.auth_reset_key("rst-1") == f"auth:reset:{hashlib.sha256(b'rst-1').hexdigest()}"
    assert "tok-1" not in rkeys.auth_verify_key("tok-1")
    assert rkeys.auth_fail_key(" User@Example.COM ") == "auth:fail:user@example.com"
    assert rkeys.guest_key("g-1") == "guest:g-1"
    assert rkeys.rate_limit_key("quiz", "127.0.0.1") == "rl:quiz:127.0.0.1"
    assert rkeys.cache_key("campus", "map") == "cache:campus:map"

    assert rkeys.gb_state_key(7) == "gb:7:state"
    assert rkeys.gb_alive_key(7) == "gb:7:alive"
    assert rkeys.gb_answered_key(7, 3) == "gb:7:answered:3"
    assert rkeys.gb_correct_key(7, 3) == "gb:7:correct:3"
    assert rkeys.gb_dist_key(7, 3) == "gb:7:dist:3"
    assert rkeys.gb_board_key(7) == "gb:7:board"
    assert rkeys.gb_answers_stream(7) == "gb:7:answers"
    assert rkeys.gb_broadcast_channel(7) == "gb:7:broadcast"
    assert rkeys.gb_ticket_key("t-1") == "gb:ticket:t-1"
    assert rkeys.gb_online_key(7, "rt-a") == "gb:7:online:rt-a"
    assert rkeys.presence_inst_key("rt-a") == "presence:inst:rt-a"
    assert rkeys.PRESENCE_INSTANCES_KEY == "presence:instances"
    assert rkeys.views_post_key(99) == "views:post:99"

    assert rkeys.STREAM_EVENTS_ATTEMPT == "events:attempt"
    assert rkeys.STREAM_EVENTS_CONTENT == "events:content"
    assert rkeys.STREAM_EVENTS_VIEWS == "events:views"
    assert rkeys.dlq_stream("events:attempt") == "dlq:events:attempt"
    assert rkeys.dlq_stream(rkeys.gb_answers_stream(7)) == "dlq:gb:7:answers"

    assert rkeys.AUTH_REFRESH_TTL_SEC == 14 * 86400
    assert rkeys.AUTH_VERIFY_TTL_SEC == 86400
    assert rkeys.AUTH_RESET_TTL_SEC == 1800
    assert rkeys.AUTH_FAIL_TTL_SEC == 900
    assert rkeys.AUTH_OAUTH_TTL_SEC == 600
    assert rkeys.GUEST_TTL_SEC == 10800
    assert rkeys.RATE_LIMIT_TTL_SEC == 60
    assert rkeys.AI_BUDGET_TTL_SEC == 2 * 86400
    assert rkeys.AI_USAGE_TTL_SEC == 2 * 86400
    assert rkeys.GB_EVENT_TTL_SEC == 86400
    assert rkeys.GB_TICKET_TTL_SEC == 30
    assert rkeys.GB_ONLINE_TTL_SEC == 10
    assert rkeys.PRESENCE_INST_TTL_SEC == 10


def test_ai_redis_keys_use_kst_date_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_TZ", "Asia/Seoul")
    get_settings.cache_clear()
    try:
        before_kst_midnight = datetime(2026, 12, 10, 14, 59, 59, tzinfo=UTC)
        at_kst_midnight = datetime(2026, 12, 10, 15, 0, 0, tzinfo=UTC)

        assert rkeys.ai_budget_key(before_kst_midnight) == "ai:budget:20261210"
        assert rkeys.ai_budget_key(at_kst_midnight) == "ai:budget:20261211"
        assert rkeys.ai_usage_key(42, before_kst_midnight) == "ai:usage:42:20261210"
        assert rkeys.ai_usage_key(42, at_kst_midnight) == "ai:usage:42:20261211"
    finally:
        get_settings.cache_clear()


async def test_get_redis_rejects_url_change_until_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url_a = "redis://:pass-a@localhost:6379/5"
    url_b = "redis://:pass-b@localhost:6379/6"

    await rkeys.close_redis()
    try:
        monkeypatch.setenv("REDIS_URL", url_a)
        get_settings.cache_clear()
        client_a = rkeys.get_redis()
        assert rkeys.get_redis() is client_a

        monkeypatch.setenv("REDIS_URL", url_b)
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="close_redis") as exc_info:
            rkeys.get_redis()
        assert "pass-a" not in str(exc_info.value)
        assert "pass-b" not in str(exc_info.value)

        await rkeys.close_redis()
        client_b = rkeys.get_redis()
        assert client_b is not client_a
    finally:
        await rkeys.close_redis()
        get_settings.cache_clear()


async def test_redis_client_ping() -> None:
    client = rkeys.get_redis()
    try:
        assert await client.ping() is True
    finally:
        await rkeys.close_redis()
