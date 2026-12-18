from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Iterator
from typing import Any
from unittest import mock

import pytest
import redis as redis_lib
from django.conf import settings as django_settings
from django.db import connections
from django.test import override_settings
from django.utils.dateparse import parse_datetime
from drf_spectacular.generators import SchemaGenerator
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.assistant.guards import ai_budget_key
from apps.campus.presence import presence_inst_key, presence_instances_key
from apps.common import metrics
from apps.common.cache import cache_off_key, cached_public_get
from apps.common.redis import delete_by_prefix, get_redis, rkey
from apps.common.time import utc_now
from apps.common.ws.runtime import ws_runtime
from apps.control_room import services
from apps.goldenbell.models import GbEventStatus
from apps.goldenbell.redis_lua import GbKeys
from apps.goldenbell.services import create_demo_event

METRICS_URL = "/api/v1/control-room/metrics"
CACHE_URL = "/api/v1/control-room/cache"
VALID_PW = "CampusPass123"


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch, settings: Any) -> Iterator[None]:
    settings.CONTROL_ROOM_DEMO = False
    settings.REQUEST_METRICS_ENABLED = True
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    metrics.reset_metrics_state_for_tests()
    # celery control.ping waits for replies; no worker runs in tests
    monkeypatch.setattr(services, "_celery_workers", lambda: 2)
    yield
    delete_by_prefix(prefix)


@pytest.fixture
def client() -> APIClient:
    return APIClient()


def _user(role: str = UserRole.USER) -> User:
    n = User.objects.count() + 1
    return User.objects.create_user(
        email=f"ctrl{n}@example.com", password=VALID_PW, nickname=f"ctrl{n}", role=role
    )


def _auth(user: User) -> dict[str, str]:
    tok, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {tok}"}


def _seed_http(window_offset: int, *, latencies: list[float], errors: int = 0) -> None:
    r = get_redis()
    now = time.time() - metrics.WINDOW_SEC * window_offset
    pipe = r.pipeline(transaction=False)
    for i, latency in enumerate(latencies):
        metrics._queue_http(
            pipe, status_code=500 if i < errors else 200, latency_ms=latency, now=now
        )
    pipe.execute()


# --- metrics helpers -----------------------------------------------------------------------


def test_bucket_and_p95() -> None:
    assert metrics.bucket_field(0.4) == "le:5"
    assert metrics.bucket_field(5) == "le:5"
    assert metrics.bucket_field(5.1) == "le:10"
    assert metrics.bucket_field(99999) == "le:inf"
    assert metrics.p95_from_histogram({}) is None
    assert metrics.p95_from_histogram({"le:25": 95, "le:1000": 5}) == 25
    assert metrics.p95_from_histogram({"le:25": 94, "le:1000": 6}) == 1000
    assert metrics.p95_from_histogram({"le:inf": 3}) == metrics.LATENCY_BUCKETS_MS[-1]


def test_should_record_paths() -> None:
    assert metrics.should_record("/api/v1/posts")
    assert not metrics.should_record("/api/v1/health")
    assert not metrics.should_record("/api/v1/control-room/metrics")
    assert not metrics.should_record("/api/schema/")
    assert not metrics.should_record("/admin/")
    with override_settings(REQUEST_METRICS_ENABLED=False):
        assert not metrics.should_record("/api/v1/posts")


@pytest.mark.django_db
def test_middleware_records_api_requests(client: APIClient) -> None:
    assert client.get("/api/v1/golden-bell/events").status_code == 200
    assert client.get("/api/v1/nope").status_code == 404
    client.get("/api/v1/health")
    client.get(METRICS_URL)

    # sum the current and previous window in case the requests crossed a boundary
    window = metrics.window_of(time.time())
    r = get_redis()
    windows = (window, window - metrics.WINDOW_SEC)
    hashes = [r.hgetall(metrics.http_key(w)) for w in windows]
    assert sum(int(h.get("n", 0)) for h in hashes) == 2
    assert all("e5xx" not in h for h in hashes)
    assert any(r.sismember(metrics.inst_key(w), ws_runtime.instance_id) for w in windows)
    populated_windows = [w for w, h in zip(windows, hashes, strict=True) if h]
    assert populated_windows
    for w in populated_windows:
        assert 0 < r.ttl(metrics.http_key(w)) <= metrics.WINDOW_TTL_SEC


def test_recording_pauses_after_redis_error() -> None:
    broken = mock.MagicMock()
    broken.pipeline.side_effect = redis_lib.exceptions.ConnectionError("down")
    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=broken):
        metrics.record_http("/api/v1/posts", 200, 3.0)
        metrics.record_http("/api/v1/posts", 200, 3.0)
    assert broken.pipeline.call_count == 1  # second call skipped during the pause window


@pytest.mark.django_db
def test_excluded_paths_record_instance_without_counting_requests(client: APIClient) -> None:
    assert client.get(METRICS_URL).status_code == 200
    assert client.get("/api/v1/health").status_code == 200

    window = metrics.window_of(time.time())
    r = get_redis()
    windows = (window, window - metrics.WINDOW_SEC)
    hashes = [r.hgetall(metrics.http_key(w)) for w in windows]
    assert sum(int(h.get("n", 0)) for h in hashes) == 0

    inst_windows = [w for w in windows if r.sismember(metrics.inst_key(w), ws_runtime.instance_id)]
    assert inst_windows
    for w in inst_windows:
        assert 0 < r.ttl(metrics.inst_key(w)) <= metrics.WINDOW_TTL_SEC

    # Next uncached poll sees this ASGI instance without counting poll traffic.
    r.delete(services.metrics_cache_key(), services.metrics_stale_key())
    data = client.get(METRICS_URL).json()["data"]
    assert data["servers"]["asgi"] == 1
    assert data["traffic"]["requests"] == 0


class _CachedView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @cached_public_get("ctrltest")
    def get(self, request: Request) -> Response:
        return Response({"ok": True})


def test_cache_hit_rate_counts_hit_miss_bypass() -> None:
    factory = APIRequestFactory()
    view = _CachedView.as_view()
    view(factory.get("/api/v1/ctrltest"))  # miss
    view(factory.get("/api/v1/ctrltest"))  # hit
    get_redis().set(cache_off_key(), "1", ex=30)
    view(factory.get("/api/v1/ctrltest"))  # bypass
    rate = metrics.read_cache_hit_rate(get_redis(), time.time() + metrics.WINDOW_SEC)
    assert rate == round(1 / 3, 4)


# --- GET /control-room/metrics -------------------------------------------------------------


@pytest.mark.django_db
def test_metrics_empty_shape(client: APIClient) -> None:
    res = client.get(METRICS_URL)
    assert res.status_code == 200
    assert res["Cache-Control"] == "public, max-age=5"
    data = res.json()["data"]
    assert data["source"] == "redis_only"
    assert data["servers"] == {"asgi": 0, "celery_workers": 2}
    assert data["traffic"] == {
        "window_sec": 60,
        "requests": 0,
        "rps": 0.0,
        "p95_ms": None,
        "error_rate": None,
    }
    assert data["realtime"] == {"campus_online": 0, "golden_bell_online": None}
    assert data["cache"]["enabled"] is True
    assert data["cache"]["hit_rate"] is None
    assert data["cache"]["toggle_available"] is False
    assert data["ai"]["mode"] == django_settings.LLM_MODE
    assert data["ai"]["tokens_today"] == 0
    assert data["golden_bell"]["live_event_id"] is None


@pytest.mark.django_db
def test_metrics_traffic_presence_queues_ai(client: APIClient) -> None:
    _seed_http(1, latencies=[20.0] * 95 + [900.0] * 5, errors=2)
    _seed_http(7, latencies=[5.0] * 50)  # older than 60 s → ignored
    r = get_redis()
    now_ms = int(time.time() * 1000)
    r.zadd(presence_instances_key(), {"i1": now_ms, "i2": now_ms, "stale": now_ms - 60_000})
    r.hset(presence_inst_key("i1"), mapping={"os": 3, "_total": 3})
    r.hset(presence_inst_key("i2"), mapping={"db": 2, "_total": 4})
    r.hset(presence_inst_key("stale"), mapping={"_total": 50})
    r.rpush(rkey("dlq", "goldenbell.finalize_event"), "x", "y")
    r.set(ai_budget_key(), 1234)

    data = client.get(METRICS_URL).json()["data"]
    assert data["traffic"]["requests"] == 100
    assert data["traffic"]["rps"] == round(100 / 60, 2)
    assert data["traffic"]["p95_ms"] == 25
    assert data["traffic"]["error_rate"] == 0.02
    assert data["realtime"]["campus_online"] == 7
    assert data["queues"]["dlq"] == {"goldenbell.finalize_event": 2}
    assert data["queues"]["dlq_total"] == 2
    assert data["ai"]["tokens_today"] == 1234


@pytest.mark.django_db
def test_metrics_golden_bell_live(client: APIClient) -> None:
    event = create_demo_event(questions_count=1)
    event.status = GbEventStatus.LIVE
    event.save(update_fields=["status"])
    keys = GbKeys(event.pk)
    r = get_redis()
    now_ms = int(time.time() * 1000)
    r.zadd(keys.instances, {"a": now_ms, "b": now_ms})
    r.hset(keys.stats("a"), mapping={"online": 20, "answers_per_sec": 5, "p95_ms": 9})
    r.hset(keys.stats("b"), mapping={"online": 12, "answers_per_sec": 3, "p95_ms": 14})

    data = client.get(METRICS_URL).json()["data"]
    assert data["golden_bell"] == {
        "live_event_id": event.pk,
        "online": 32,
        "answers_per_sec": 8,
        "servers": 2,
    }
    assert data["realtime"]["golden_bell_online"] == 32


@pytest.mark.django_db
def test_metrics_shared_copy_and_toggle_invalidates(client: APIClient) -> None:
    first = client.get(METRICS_URL).json()["data"]
    second = client.get(METRICS_URL).json()["data"]
    assert first["generated_at"] == second["generated_at"]

    services.toggle_cache(enabled=False, duration_sec=30)
    third = client.get(METRICS_URL).json()["data"]
    assert third["generated_at"] != first["generated_at"]
    assert third["cache"]["enabled"] is False
    assert third["cache"]["disabled_until"] is not None


@pytest.mark.django_db
def test_toggle_during_compute_is_not_cached(client: APIClient) -> None:
    real = services.compute_metrics

    def compute_then_toggle(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = real(*args, **kwargs)
        services.toggle_cache(enabled=False, duration_sec=30)
        return result

    with mock.patch.object(services, "compute_metrics", side_effect=compute_then_toggle):
        stale = client.get(METRICS_URL).json()["data"]
    assert stale["cache"]["enabled"] is True
    assert get_redis().get(services.metrics_cache_key()) is None
    assert get_redis().get(services.metrics_stale_key()) is None
    assert client.get(METRICS_URL).json()["data"]["cache"]["enabled"] is False


@pytest.mark.django_db
def test_metrics_lock_returns_stale_copy_without_recomputing(client: APIClient) -> None:
    first = client.get(METRICS_URL).json()["data"]
    r = get_redis()
    assert r.exists(services.metrics_lock_key()) == 0

    # Expire only the fresh 5s copy while another worker holds the recompute lock.
    r.delete(services.metrics_cache_key())
    r.set(services.metrics_lock_key(), "other-worker", nx=True, px=2000)

    with mock.patch.object(
        services, "compute_metrics", side_effect=AssertionError("must not recompute")
    ):
        second = client.get(METRICS_URL).json()["data"]

    assert second["generated_at"] == first["generated_at"]


@pytest.mark.django_db
def test_metrics_lock_waits_for_holder_when_no_stale_copy(
    client: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = get_redis()
    r.set(services.metrics_lock_key(), "other-worker", nx=True, px=2000)
    expected = {
        "generated_at": "2026-12-18T00:00:00Z",
        "source": "redis_only",
        "servers": {"asgi": 1, "celery_workers": 1},
        "traffic": {
            "window_sec": 60,
            "requests": 5,
            "rps": 0.08,
            "p95_ms": 25,
            "error_rate": 0.0,
        },
        "realtime": {"campus_online": 0, "golden_bell_online": None},
        "cache": {
            "enabled": True,
            "disabled_until": None,
            "hit_rate": None,
            "toggle_available": False,
        },
        "ai": {"mode": "mock", "tokens_today": 0, "budget_tokens": None},
        "queues": {"pending": 0, "dlq": {}, "dlq_total": 0},
        "golden_bell": {
            "live_event_id": None,
            "online": None,
            "answers_per_sec": None,
            "servers": None,
        },
    }
    sleeps = 0

    def _fake_sleep(_sec: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps == 2:
            r.set(services.metrics_cache_key(), json.dumps(expected), ex=5)

    monkeypatch.setattr(services.time, "sleep", _fake_sleep)
    with mock.patch.object(
        services, "compute_metrics", side_effect=AssertionError("must use holder's copy")
    ):
        res = client.get(METRICS_URL)

    assert res.status_code == 200
    assert res.json()["data"]["generated_at"] == expected["generated_at"]
    assert sleeps == 2


@pytest.mark.django_db
def test_metrics_lock_falls_back_to_compute_after_short_wait(
    client: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = get_redis()
    r.set(services.metrics_lock_key(), "other-worker", nx=True, px=2000)
    monkeypatch.setattr(services.time, "sleep", lambda _sec: None)

    res = client.get(METRICS_URL)
    assert res.status_code == 200
    assert res.json()["data"]["source"] == "redis_only"


@pytest.mark.django_db
def test_metrics_lock_released_on_compute_error() -> None:
    with (
        mock.patch.object(services, "compute_metrics", side_effect=RuntimeError("boom")),
        pytest.raises(RuntimeError, match="boom"),
    ):
        services.get_metrics(serialize=lambda d: d)
    assert get_redis().exists(services.metrics_lock_key()) == 0


@pytest.mark.django_db(transaction=True)
def test_concurrent_cold_polls_compute_once_with_slow_ping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.control_room.serializers import ControlRoomMetricsSerializer

    assert (
        services.METRICS_LOCK_WAIT_SEC * services.METRICS_LOCK_WAIT_ATTEMPTS
        >= services.CELERY_PING_TIMEOUT_SEC + 0.3
    )

    def _slow_ping() -> int:
        time.sleep(0.5)
        return 2

    monkeypatch.setattr(services, "_celery_workers", _slow_ping)

    real_compute = services.compute_metrics
    count_lock = threading.Lock()
    compute_calls = 0

    def _counted_compute(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal compute_calls
        with count_lock:
            compute_calls += 1
        return real_compute(*args, **kwargs)

    workers = 6
    barrier = threading.Barrier(workers)
    results: list[dict[str, Any]] = []
    errors: list[BaseException] = []

    def _poll() -> None:
        try:
            barrier.wait(timeout=5.0)
            data = services.get_metrics(serialize=lambda d: ControlRoomMetricsSerializer(d).data)
            with count_lock:
                results.append(data)
        except BaseException as exc:  # pragma: no cover - surfaced below
            with count_lock:
                errors.append(exc)
        finally:
            connections.close_all()

    with mock.patch.object(services, "compute_metrics", side_effect=_counted_compute):
        threads = [threading.Thread(target=_poll) for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
            assert not t.is_alive()

    assert not errors
    assert len(results) == workers
    assert compute_calls == 1
    assert len({r["generated_at"] for r in results}) == 1
    assert all(r["servers"]["celery_workers"] == 2 for r in results)


def test_celery_workers_counts_all_replies(monkeypatch: pytest.MonkeyPatch) -> None:
    from config.celery import app as celery_app

    # Undo _clean's stub to exercise the real _celery_workers wrapper.
    monkeypatch.undo()
    ping_mock = mock.MagicMock(
        return_value=[
            {"celery@node1": {"ok": "pong"}},
            {"celery@node2": {"ok": "pong"}},
        ]
    )
    with mock.patch.object(celery_app.control, "ping", ping_mock):
        count = services._celery_workers()

    assert count == 2
    ping_mock.assert_called_once_with(timeout=services.CELERY_PING_TIMEOUT_SEC)
    assert "limit" not in ping_mock.call_args.kwargs


@pytest.mark.django_db
def test_metrics_when_redis_down(client: APIClient) -> None:
    broken = mock.MagicMock()
    broken.mget.side_effect = redis_lib.exceptions.ConnectionError("down")
    celery_mock = mock.MagicMock(return_value=2)
    with (
        mock.patch("apps.control_room.services.get_redis", return_value=broken),
        mock.patch.object(services, "_celery_workers", celery_mock),
    ):
        res = client.get(METRICS_URL)
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["traffic"]["requests"] is None
    assert data["cache"]["enabled"] is None
    assert data["realtime"]["campus_online"] is None
    assert data["queues"] is None
    assert data["servers"]["celery_workers"] is None
    celery_mock.assert_not_called()
    broken.set.assert_not_called()
    broken.pipeline.assert_not_called()
    broken.eval.assert_not_called()


# --- PUT /control-room/cache ---------------------------------------------------------------


@pytest.mark.django_db
def test_cache_toggle_permission_order(client: APIClient) -> None:
    body = {"cache_enabled": False, "duration_sec": 30}
    assert client.put(CACHE_URL, body, format="json").status_code == 401
    res = client.put(CACHE_URL, body, format="json", **_auth(_user()))
    assert res.status_code == 403
    assert res.json()["error"]["details"] == {}
    res = client.put(CACHE_URL, body, format="json", **_auth(_user(UserRole.ADMIN)))
    assert res.status_code == 403
    assert res.json()["error"]["details"] == {"reason": "demo_only"}
    assert get_redis().exists(cache_off_key()) == 0


@pytest.mark.django_db
@override_settings(CONTROL_ROOM_DEMO=True)
def test_cache_toggle_off_and_on(client: APIClient) -> None:
    admin = _auth(_user(UserRole.ADMIN))
    for bad in (
        {"cache_enabled": "false"},
        {"cache_enabled": 0},
        {"cache_enabled": False, "duration_sec": 9},
        {"cache_enabled": False, "duration_sec": 121},
        {"cache_enabled": False, "duration_sec": True},
        {},
    ):
        res = client.put(CACHE_URL, bad, format="json", **admin)
        assert res.status_code == 400, bad

    before = utc_now()
    res = client.put(CACHE_URL, {"cache_enabled": False}, format="json", **admin)
    assert res.status_code == 200
    assert res["Cache-Control"] == "no-store"
    state = res.json()["data"]
    assert state["enabled"] is False
    assert state["disabled_until"] is not None
    ttl = get_redis().ttl(cache_off_key())
    assert 25 <= ttl <= 30
    assert client.get(METRICS_URL).json()["data"]["cache"]["toggle_available"] is True
    assert client.get(METRICS_URL).json()["data"]["cache"]["enabled"] is False

    res = client.put(CACHE_URL, {"cache_enabled": True}, format="json", **admin)
    assert res.status_code == 200
    on_state = res.json()["data"]
    assert on_state == {
        "enabled": True,
        "disabled_until": None,
        "changed_at": on_state["changed_at"],
    }
    assert get_redis().exists(cache_off_key()) == 0
    assert client.get(METRICS_URL).json()["data"]["cache"]["enabled"] is True
    off_changed_at = parse_datetime(state["changed_at"])
    on_changed_at = parse_datetime(on_state["changed_at"])
    assert off_changed_at is not None and off_changed_at >= before
    assert on_changed_at is not None and on_changed_at >= off_changed_at


@pytest.mark.django_db
@override_settings(CONTROL_ROOM_DEMO=True)
def test_cache_toggle_audit_log_includes_user_id_and_only_off_duration(
    client: APIClient, caplog: pytest.LogCaptureFixture
) -> None:
    admin_user = _user(UserRole.ADMIN)
    admin = _auth(admin_user)
    with caplog.at_level(logging.INFO, logger="apps.control_room.services"):
        res_off = client.put(
            CACHE_URL, {"cache_enabled": False, "duration_sec": 45}, format="json", **admin
        )
        res_on = client.put(CACHE_URL, {"cache_enabled": True}, format="json", **admin)

    assert res_off.status_code == 200
    assert res_on.status_code == 200
    messages = [
        rec.getMessage() for rec in caplog.records if rec.name == "apps.control_room.services"
    ]
    assert len(messages) == 2
    assert f"user_id={admin_user.id}" in messages[0]
    assert "duration_sec=45" in messages[0]
    assert admin_user.email not in messages[0]
    assert f"user_id={admin_user.id}" in messages[1]
    assert "duration_sec" not in messages[1]
    assert admin_user.email not in messages[1]


def test_openapi_schema_uses_control_room_source_enum() -> None:
    schema = SchemaGenerator().get_schema(request=None, public=True)
    schemas = schema["components"]["schemas"]
    assert "ControlRoomSourceEnum" in schemas
    assert "SourceEnum" not in schemas
    assert schemas["ControlRoomSourceEnum"]["enum"] == ["prometheus", "redis_only"]
    metrics_props = schemas["ControlRoomMetrics"]["properties"]
    assert metrics_props["source"]["$ref"] == "#/components/schemas/ControlRoomSourceEnum"


@pytest.mark.django_db
def test_methods(client: APIClient) -> None:
    assert client.post(METRICS_URL).status_code == 405
    assert client.get(CACHE_URL, **_auth(_user(UserRole.ADMIN))).status_code == 405


@pytest.mark.django_db(transaction=True)
async def test_async_middleware_records_requests() -> None:
    """ASGI requests are recorded too (Django runs this middleware in whichever mode the
    inner chain needs; with sync-only inner middleware that is the sync branch in a thread)."""
    from django.test import AsyncClient

    res = await AsyncClient().get("/api/v1/does-not-exist")
    assert res.status_code == 404
    window = metrics.window_of(time.time())
    r = get_redis()
    total = sum(
        int(r.hget(metrics.http_key(w), "n") or 0) for w in (window, window - metrics.WINDOW_SEC)
    )
    assert total == 1
