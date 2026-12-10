from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import Depends
from pydantic import ValidationError

from campus_common import Settings, create_app, get_settings, ip_rate_limit
from campus_common.client_ip import UNKNOWN_CLIENT_IP, get_client_ip, resolve_client_ip
from campus_common.rate_limit import enforce_rate_limit, hit_rate_limit
from campus_common.redis import close_redis, get_redis, rate_limit_key

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("forwarded", "peer", "hops", "expected"),
    [
        ([], "127.0.0.1", 0, "127.0.0.1"),
        (["1.1.1.1"], "127.0.0.1", 0, "127.0.0.1"),  # hops=0 ignores XFF entirely
        (["198.51.100.7"], "10.0.0.2", 1, "198.51.100.7"),
        # prod: <forged...>, viewer (CloudFront), edge (ALB) -> 2nd from the right
        (["6.6.6.6, 203.0.113.9, 130.176.0.1"], "10.0.0.2", 2, "203.0.113.9"),
        (["6.6.6.6", "203.0.113.9, 130.176.0.1"], "10.0.0.2", 2, "203.0.113.9"),
        (["130.176.0.1"], "10.0.0.2", 2, "10.0.0.2"),  # fewer entries than hops -> peer
        (["not-an-ip, 130.176.0.1"], "10.0.0.2", 2, "10.0.0.2"),
        ([" 2001:DB8::1 , 130.176.0.1"], "10.0.0.2", 2, "2001:db8::1"),
        ([], None, 0, UNKNOWN_CLIENT_IP),
    ],
)
def test_resolve_client_ip(
    forwarded: list[str], peer: str | None, hops: int, expected: str
) -> None:
    assert resolve_client_ip(forwarded, peer, hops) == expected


def test_auth_and_quiz_settings_defaults_and_env_example() -> None:
    settings = Settings(_env_file=None)
    assert settings.trusted_proxy_hops == 0
    assert settings.guest_rate_limit_per_min == 60
    assert settings.quiz_anon_rate_limit_per_min == 30
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for line in (
        "TRUSTED_PROXY_HOPS=0",
        "GUEST_RATE_LIMIT_PER_MIN=60",
        "QUIZ_ANON_RATE_LIMIT_PER_MIN=30",
        "RT_MAX_CONNECTIONS_PER_IP=200",
    ):
        assert f"\n{line}\n" in example


def test_rt_max_connections_per_ip_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings(_env_file=None).rt_max_connections_per_ip == 200
    monkeypatch.setenv("RT_MAX_CONNECTIONS_PER_IP", "0")  # 0 = unlimited (load tests)
    assert Settings(_env_file=None).rt_max_connections_per_ip == 0
    monkeypatch.setenv("RT_MAX_CONNECTIONS_PER_IP", "-1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_fixed_window_rate_limit() -> None:
    redis = get_redis()
    scope = f"test_{uuid4().hex[:8]}"
    try:
        results = [
            await hit_rate_limit(redis, scope, "1.2.3.4", 2, window_sec=60) for _ in range(3)
        ]
        assert [r.allowed for r in results] == [True, True, False]
        assert [r.remaining for r in results] == [1, 0, 0]
        assert 0 < results[-1].retry_after_sec <= 60
        assert 0 < await redis.ttl(rate_limit_key(scope, "1.2.3.4")) <= 60

        assert await enforce_rate_limit(redis, scope, "other", 0) is None  # 0 = disabled
        with pytest.raises(Exception) as excinfo:
            await enforce_rate_limit(redis, scope, "1.2.3.4", 2)
        error = excinfo.value
        assert getattr(error, "status", None) == 429
        assert error.headers["X-RateLimit-Remaining"] == "0"
        assert int(error.headers["Retry-After"]) >= 1
    finally:
        await redis.delete(rate_limit_key(scope, "1.2.3.4"))
        await close_redis()


async def test_ip_rate_limit_dependency_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    scope = f"dep_{uuid4().hex[:8]}"
    app = create_app("rl-test", health_path="/health")

    @app.get("/limited", dependencies=[Depends(ip_rate_limit(scope, lambda s: 2))])
    async def limited() -> dict[str, bool]:
        return {"ok": True}

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"X-Forwarded-For": "203.0.113.50"}
            first = await client.get("/limited", headers=headers)
            second = await client.get("/limited", headers=headers)
            third = await client.get("/limited", headers=headers)
            other_ip = await client.get("/limited", headers={"X-Forwarded-For": "203.0.113.51"})
        assert (first.status_code, second.status_code, third.status_code) == (200, 200, 429)
        assert first.headers["X-RateLimit-Remaining"] == "1"
        assert second.headers["X-RateLimit-Remaining"] == "0"
        body = third.json()["error"]
        assert body["code"] == "RATE_LIMITED"
        assert body["details"]["retry_after_sec"] >= 1
        assert third.headers["Retry-After"] == str(body["details"]["retry_after_sec"])
        assert third.headers["X-RateLimit-Remaining"] == "0"
        assert other_ip.status_code == 200
    finally:
        redis = get_redis()
        await redis.delete(
            rate_limit_key(scope, "203.0.113.50"), rate_limit_key(scope, "203.0.113.51")
        )
        await close_redis()
        get_settings.cache_clear()


def test_get_client_ip_reads_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from starlette.requests import Request

    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-for", b"9.9.9.9, 198.51.100.1")],
        "client": ("10.0.0.9", 1234),
    }
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "0")
    get_settings.cache_clear()
    assert get_client_ip(Request(scope)) == "10.0.0.9"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    assert get_client_ip(Request(scope)) == "198.51.100.1"
    get_settings.cache_clear()
