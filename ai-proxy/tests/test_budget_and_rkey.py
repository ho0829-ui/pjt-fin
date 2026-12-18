"""Tests for global daily budget Lua atomicity, boundaries, KST date, TTL, and rkey parity."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient

from app.budget import (
    AI_BUDGET_TTL_SEC,
    BudgetReservation,
    ai_budget_key,
    read_budget_used,
    refund_budget,
    reserve_budget,
    service_date,
    settle_budget,
)
from app.config import get_settings, reset_settings_cache
from app.redis_store import get_async_redis, rkey


def test_rkey_matches_django_convention() -> None:
    assert rkey("ai", "budget", "20261212", prefix="") == "ai:budget:20261212"
    assert rkey("ai", "budget", "20261212", prefix="test:3:abc:") == "test:3:abc:ai:budget:20261212"
    assert rkey("ai", None, "", "usage", 42, prefix="p:") == "p:ai:usage:42"
    with pytest.raises(ValueError):
        rkey("", None, prefix="p:")


def test_kst_service_date_boundary() -> None:
    # 2026-12-11 14:59:59 UTC == 2026-12-11 23:59:59 KST
    before_midnight = datetime(2026, 12, 11, 14, 59, 59, tzinfo=UTC)
    assert service_date(before_midnight) == date(2026, 12, 11)
    # 2026-12-11 15:00:00 UTC == 2026-12-12 00:00:00 KST
    at_midnight = datetime(2026, 12, 11, 15, 0, 0, tzinfo=UTC)
    assert service_date(at_midnight) == date(2026, 12, 12)


async def test_budget_reserve_settle_refund_boundaries_and_ttl(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "100")
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)
    day = date(2026, 12, 12)
    key = ai_budget_key(day, settings=cfg)

    # Reserve 60 -> settle to 40 -> total is 40 with 2-day TTL
    res1 = await reserve_budget(redis, cfg, 60, day=day)
    assert res1 is not None
    assert await read_budget_used(redis, cfg, day=day) == 60
    ttl = await redis.ttl(key)
    assert 0 < ttl <= AI_BUDGET_TTL_SEC

    await settle_budget(redis, res1, 40)
    assert await read_budget_used(redis, cfg, day=day) == 40
    # Idempotent second settle does nothing
    await settle_budget(redis, res1, 10)
    assert await read_budget_used(redis, cfg, day=day) == 40

    # Reserve 59 -> total = 99 (limit - 1) -> next reserve still allowed (soft cap)
    res2 = await reserve_budget(redis, cfg, 59, day=day)
    assert res2 is not None
    assert await read_budget_used(redis, cfg, day=day) == 99

    # Refund res2 -> back to 40, then set exactly to limit (100) -> refused
    await refund_budget(redis, res2)
    assert await read_budget_used(redis, cfg, day=day) == 40

    await redis.set(key, "99", ex=AI_BUDGET_TTL_SEC)
    res_at_minus_1 = await reserve_budget(redis, cfg, 1, day=day)
    assert res_at_minus_1 is not None
    assert await read_budget_used(redis, cfg, day=day) == 100

    # At exact limit (100) -> refused
    assert await reserve_budget(redis, cfg, 1, day=day) is None
    assert await read_budget_used(redis, cfg, day=day) == 100

    # Settlement clamps at 0 (never negative)
    await redis.set(key, "10", ex=AI_BUDGET_TTL_SEC)
    await settle_budget(redis, BudgetReservation(key=key, day=day, reserved=100), 0)
    assert await read_budget_used(redis, cfg, day=day) == 0


async def test_budget_concurrent_reservations_soft_cap_overshoots_by_at_most_one(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Soft cap (06-ai §4): a reservation is refused only once ``used >= limit``, so concurrent
    reservations may overshoot the limit by at most one reservation, never more."""
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "500")
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)

    # Exact division: 5 x 100 lands exactly on the limit, the other 15 are refused.
    day = date(2026, 12, 12)
    results = await asyncio.gather(*(reserve_budget(redis, cfg, 100, day=day) for _ in range(20)))
    succeeded = [r for r in results if r is not None]
    assert len(succeeded) == 5
    assert await read_budget_used(redis, cfg, day=day) == 500

    # Non-dividing size: 300 + 300 = 600 > 500 is allowed (second one started below the
    # limit), a third is refused -> overshoot is bounded by one reservation (< 500 + 300).
    other_day = date(2026, 12, 13)
    results = await asyncio.gather(
        *(reserve_budget(redis, cfg, 300, day=other_day) for _ in range(20))
    )
    succeeded = [r for r in results if r is not None]
    assert len(succeeded) == 2
    used = await read_budget_used(redis, cfg, day=other_day)
    assert used == 600
    assert used < 500 + 300


async def test_embed_purpose_content_skips_budget_while_query_consumes_it(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10")
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)
    headers = {"X-Internal-Token": proxy_env["token"]}

    # Exhaust budget manually
    key = ai_budget_key(settings=cfg)
    await redis.set(key, "10", ex=AI_BUDGET_TTL_SEC)

    # purpose="content" must NOT be blocked or change ai:budget (P-1)
    r_content = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["content chunk text"], "purpose": "content"},
    )
    assert r_content.status_code == 200
    assert await read_budget_used(redis, cfg) == 10

    # purpose="query" IS blocked by exhausted budget -> 429 AI_BUDGET_EXCEEDED
    r_query_blocked = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["user query"], "purpose": "query"},
    )
    assert r_query_blocked.status_code == 429
    assert r_query_blocked.json()["error"]["code"] == "AI_BUDGET_EXCEEDED"

    # With sufficient budget, purpose="query" records actual tokens
    await redis.set(key, "0", ex=AI_BUDGET_TTL_SEC)
    r_query_ok = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["hello"], "purpose": "query"},
    )
    assert r_query_ok.status_code == 200
    tokens = r_query_ok.json()["tokens"]
    assert tokens > 0
    assert await read_budget_used(redis, cfg) == tokens
