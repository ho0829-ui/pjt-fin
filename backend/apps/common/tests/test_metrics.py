from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Any
from unittest import mock

import pytest
import redis as redis_lib
from django.test import Client, override_settings

from apps.common import metrics, middleware
from apps.common.redis import get_redis


@pytest.fixture(autouse=True)
def _reset_metrics(settings: Any) -> Iterator[None]:
    settings.REQUEST_METRICS_ENABLED = True
    metrics.reset_metrics_state_for_tests()
    yield
    metrics.reset_metrics_state_for_tests()


def test_metrics_redis_client_uses_short_timeout_separate_pool() -> None:
    assert metrics.METRICS_REDIS_CONNECT_TIMEOUT_SEC == 1.0
    assert metrics.METRICS_REDIS_SOCKET_TIMEOUT_SEC == 0.2
    assert metrics.METRICS_REDIS_MAX_CONNECTIONS == 16
    assert metrics.METRICS_REDIS_POOL_TIMEOUT_SEC == 0.05

    metrics_client = metrics._get_metrics_redis()
    shared_client = get_redis()
    assert metrics_client is not shared_client

    pool = metrics_client.connection_pool
    assert isinstance(pool, redis_lib.BlockingConnectionPool)
    assert pool.max_connections == metrics.METRICS_REDIS_MAX_CONNECTIONS
    assert pool.timeout == metrics.METRICS_REDIS_POOL_TIMEOUT_SEC
    conn_kwargs = pool.connection_kwargs
    assert conn_kwargs["socket_connect_timeout"] == metrics.METRICS_REDIS_CONNECT_TIMEOUT_SEC
    assert conn_kwargs["socket_timeout"] == metrics.METRICS_REDIS_SOCKET_TIMEOUT_SEC


def test_pool_exhaustion_skips_sample_without_pausing() -> None:
    metrics_client = metrics._get_metrics_redis()
    pool = metrics_client.connection_pool
    assert isinstance(pool, redis_lib.BlockingConnectionPool)

    r = get_redis()
    before_window = metrics.window_of(time.time())
    for w in (before_window, before_window - metrics.WINDOW_SEC):
        r.delete(metrics.http_key(w), metrics.inst_key(w))

    held = [pool.get_connection() for _ in range(pool.max_connections)]
    try:
        # Pool is full: sample is skipped after pool timeout without tripping outage pause.
        metrics.record_http("/api/v1/posts", 200, 3.0)
        assert not metrics._failing
        assert metrics._bypass_until == 0.0
    finally:
        for conn in held:
            pool.release(conn)

    # Once connections are free, the very next call records immediately (not paused).
    metrics.record_http("/api/v1/posts", 200, 3.0)
    after_window = metrics.window_of(time.time())
    windows = (after_window, after_window - metrics.WINDOW_SEC)
    total = sum(int(r.hget(metrics.http_key(w), "n") or 0) for w in windows)
    assert total == 1
    for w in set((before_window, after_window, after_window - metrics.WINDOW_SEC)):
        r.delete(metrics.http_key(w), metrics.inst_key(w))


def test_only_one_thread_probes_redis_after_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(metrics, "_monotonic", lambda: clock[0])

    entered = threading.Event()
    release = threading.Event()
    calls = 0

    def _make_pipe(*, transaction: bool = False) -> mock.MagicMock:
        nonlocal calls
        calls += 1
        pipe = mock.MagicMock()
        if calls == 1:
            pipe.execute.side_effect = redis_lib.exceptions.TimeoutError("initial blackhole")
        else:

            def _slow_fail() -> None:
                entered.set()
                release.wait(timeout=2.0)
                raise redis_lib.exceptions.TimeoutError("still blackhole")

            pipe.execute.side_effect = _slow_fail
        return pipe

    fake = mock.MagicMock()
    fake.pipeline.side_effect = _make_pipe

    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=fake):
        # First failure enters outage state.
        metrics.record_http("/api/v1/posts", 200, 5.0)
        assert calls == 1

        # Advance past the 5s pause window so a recovery probe is allowed.
        clock[0] += metrics.REDIS_BYPASS_SEC + 0.1

        t1 = threading.Thread(target=metrics.record_http, args=("/api/v1/posts", 200, 5.0))
        t1.start()
        assert entered.wait(timeout=2.0)

        # While t1 is probing Redis, a concurrent request must skip immediately.
        metrics.record_http("/api/v1/posts", 200, 5.0)
        assert calls == 2

        release.set()
        t1.join(timeout=2.0)
        assert not t1.is_alive()

    assert calls == 2


def test_recovery_probe_clears_bypass_window(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [200.0]
    monkeypatch.setattr(metrics, "_monotonic", lambda: clock[0])

    fail_pipe = mock.MagicMock()
    fail_pipe.execute.side_effect = redis_lib.exceptions.ConnectionError("down")
    ok_pipe = mock.MagicMock()
    ok_pipe.execute.return_value = []

    fake = mock.MagicMock()
    fake.pipeline.side_effect = [fail_pipe, ok_pipe, ok_pipe]

    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=fake):
        metrics.record_http("/api/v1/posts", 200, 3.0)
        clock[0] += metrics.REDIS_BYPASS_SEC + 0.1
        # Single recovery probe succeeds and clears _bypass_until immediately.
        metrics.record_http("/api/v1/posts", 200, 3.0)
        # Immediate next call (same timestamp) is not paused.
        metrics.record_http("/api/v1/posts", 200, 3.0)

    assert fake.pipeline.call_count == 3


def test_middleware_succeeds_when_metrics_redis_times_out(client: Client) -> None:
    broken = mock.MagicMock()
    broken.pipeline.side_effect = redis_lib.exceptions.TimeoutError("blackhole")
    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=broken):
        res_health = client.get("/api/v1/health")
        res_404 = client.get("/api/v1/does-not-exist")
    assert res_health.status_code == 200
    assert res_404.status_code == 404
    assert broken.pipeline.call_count == 1


def test_arecord_http_removed_and_health_paths_shared() -> None:
    assert not hasattr(metrics, "arecord_http")
    assert middleware._HEALTH_PATHS is metrics.HEALTH_PATHS


def test_non_api_path_and_disabled_setting_skip_redis() -> None:
    spy = mock.MagicMock()
    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=spy):
        metrics.record_http("/admin/", 200, 2.0)
        with override_settings(REQUEST_METRICS_ENABLED=False):
            metrics.record_http("/api/v1/posts", 200, 2.0)
            metrics.record_http("/api/v1/control-room/metrics", 200, 2.0)
    spy.pipeline.assert_not_called()
