"""Unit tests for shared F-RT runtime, health draining 503, guards, slow consumer, and settings."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from unittest import mock

import daphne
import pytest
from autobahn.websocket.types import ConnectionDeny
from channels.testing import WebsocketCommunicator
from daphne.cli import CommandLineInterface
from daphne.ws_protocol import WebSocketProtocol
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import AsyncClient, Client, override_settings
from twisted.internet import abstract
from twisted.internet.interfaces import IPushProducer
from twisted.python.failure import Failure
from zope.interface.verify import verifyObject

from apps.common.ws.backpressure import SlowConsumerDetector, SlowConsumerProducer
from apps.common.ws.codes import (
    CLOSE_BAD_MESSAGE,
    CLOSE_MESSAGE_TOO_BIG,
    CLOSE_SERVER_RESTART,
    CLOSE_SLOW_CONSUMER,
    is_valid_server_close_code,
)
from apps.common.ws.protocol import (
    TokenBucket,
    WsProtocolError,
    decode_text_frame,
    encode_json_message,
    parse_json_message,
)
from apps.common.ws.runtime import RealtimeRuntime, ws_runtime
from config.settings.base import _parse_int_range


@pytest.fixture(autouse=True)
def _reset_runtime() -> Any:
    ws_runtime.reset_for_tests()
    yield
    ws_runtime.reset_for_tests()


# --- Health endpoints: 200 normal vs 503 during draining (middleware + view paths) ----------


@pytest.mark.django_db
def test_health_endpoints_return_200_normally_and_503_while_draining(client: Client) -> None:
    # 1. Not draining: middleware short-circuit (no Origin), view path (with Origin), and /ready
    r_mw = client.get("/api/v1/health")
    assert r_mw.status_code == 200
    assert r_mw.json() == {"data": {"status": "ok"}, "meta": {}}

    r_view = client.get("/api/v1/health", HTTP_ORIGIN="http://localhost:5203")
    assert r_view.status_code == 200
    assert r_view.json() == {"data": {"status": "ok"}, "meta": {}}

    r_ready = client.get("/api/v1/health/ready")
    assert r_ready.status_code == 200
    assert r_ready.json() == {"data": {"status": "ok"}, "meta": {}}

    # 2. While draining: all paths return 503 SERVICE_UNAVAILABLE in standard error envelope
    ws_runtime.set_draining(True)

    r_mw_503 = client.get("/api/v1/health")
    assert r_mw_503.status_code == 503
    body_mw = r_mw_503.json()
    assert body_mw["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert body_mw["error"]["details"] == {"draining": True}
    assert body_mw["error"]["trace_id"] == r_mw_503["X-Request-ID"]
    assert r_mw_503["X-Request-ID"].startswith("tr_")

    r_mw_head = client.head("/api/v1/health")
    assert r_mw_head.status_code == 503

    r_view_503 = client.get("/api/v1/health", HTTP_ORIGIN="http://localhost:5203")
    assert r_view_503.status_code == 503
    body_view = r_view_503.json()
    assert body_view["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert body_view["error"]["details"] == {"draining": True}
    assert body_view["error"]["trace_id"] == r_view_503["X-Request-ID"]

    r_ready_503 = client.get("/api/v1/health/ready")
    assert r_ready_503.status_code == 503
    body_ready = r_ready_503.json()
    assert body_ready["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert body_ready["error"]["details"] == {"draining": True}
    assert body_ready["error"]["trace_id"] == r_ready_503["X-Request-ID"]


# --- Protocol & token bucket unit tests -----------------------------------------------------


def test_protocol_frame_boundaries_and_json_validation() -> None:
    # 1024 UTF-8 bytes passes; 1025 fails with 1009
    assert decode_text_frame("a" * 1024, None) == "a" * 1024
    with pytest.raises(WsProtocolError) as ei:
        decode_text_frame("a" * 1025, None)
    assert ei.value.code == CLOSE_MESSAGE_TOO_BIG

    # Multi-byte UTF-8 boundary (341 * 3 = 1023 passes; 342 * 3 = 1026 -> 1009)
    assert len(("가" * 341).encode("utf-8")) == 1023
    assert decode_text_frame("가" * 341, None) == "가" * 341
    with pytest.raises(WsProtocolError) as ei_utf8:
        decode_text_frame("가" * 342, None)
    assert ei_utf8.value.code == CLOSE_MESSAGE_TOO_BIG

    # Binary frame -> 4400
    with pytest.raises(WsProtocolError) as ei_bin:
        decode_text_frame(None, b"\x00\x01")
    assert ei_bin.value.code == CLOSE_BAD_MESSAGE

    # Non-JSON, NaN, array, disallowed type -> 4400
    allowed = frozenset({"ping", "move"})
    for bad in ("{bad", '{"type":"ping","v":NaN}', "[1,2]", '{"type":"other"}', '{"type":1}'):
        with pytest.raises(WsProtocolError) as ei_msg:
            parse_json_message(bad, allowed)
        assert ei_msg.value.code == CLOSE_BAD_MESSAGE

    assert parse_json_message('{"type":"ping"}', allowed) == {"type": "ping"}
    assert encode_json_message({"type": "pong", "n": 1}) == '{"type":"pong","n":1}'
    with pytest.raises(ValueError):
        encode_json_message({"type": "x", "v": float("nan")})


def test_token_bucket_burst_and_refill() -> None:
    now = [100.0]
    bucket = TokenBucket(burst=10.0, refill_per_sec=2.0, clock=lambda: now[0])
    assert all(bucket.allow() for _ in range(10))
    assert bucket.allow() is False

    # After 0.4s -> 0.8 tokens (< 1) -> still refused
    now[0] += 0.4
    assert bucket.allow() is False

    # After +0.15s (total 0.55s -> 1.1 tokens) -> 1 allowed, next refused
    now[0] += 0.15
    assert bucket.allow() is True
    assert bucket.allow() is False

    # After 10s -> capped at burst 10
    now[0] += 10.0
    assert all(bucket.allow() for _ in range(10))
    assert bucket.allow() is False


# --- RealtimeRuntime draining unit tests ----------------------------------------------------


@pytest.mark.asyncio
async def test_runtime_drain_staggers_closes_runs_hooks_and_handles_timeout() -> None:
    rt = RealtimeRuntime(instance_id="test-drain-inst")
    closed_at: list[tuple[int, int, str, float]] = []
    hook_called = []

    class _FakeConn:
        def __init__(self, cid: int, *, unregister_on_close: bool = True) -> None:
            self.cid = cid
            self.unregister_on_close = unregister_on_close

        async def close_for_drain(self, *, code: int, reason: str) -> None:
            closed_at.append((self.cid, code, reason, time.monotonic()))
            if self.unregister_on_close:
                rt.unregister_connection(self)

    conns = [_FakeConn(i) for i in range(6)]
    for c in conns:
        rt.register_connection(c)

    async def _cleanup() -> None:
        hook_called.append(True)

    rt.register_drain_hook(_cleanup)

    t0 = time.monotonic()
    remaining = await rt.drain(timeout_sec=0.4)
    elapsed = time.monotonic() - t0

    assert rt.is_draining() is True
    assert remaining == 0
    assert len(closed_at) == 6
    assert all(
        code == CLOSE_SERVER_RESTART and reason == "server_restart"
        for _, code, reason, _ in closed_at
    )
    # Staggered across first half (~0.2s) and finishes well inside 0.4s
    assert elapsed < 0.45
    assert hook_called == [True]

    # Timeout case: a stuck connection that never unregisters -> returns remaining=1
    rt2 = RealtimeRuntime(instance_id="test-timeout-inst")
    stuck = _FakeConn(99, unregister_on_close=False)
    rt2.register_connection(stuck)
    left = await rt2.drain(timeout_sec=0.1)
    assert left == 1


def test_runtime_ip_limit_zero_means_unlimited() -> None:
    rt = RealtimeRuntime(instance_id="test-ip-inst")
    with override_settings(RT_MAX_CONNECTIONS_PER_IP=0):
        for _ in range(25):
            assert rt.try_acquire_ip_slot("10.0.0.1") is True
        assert rt.ip_count("10.0.0.1") == 25


# --- SlowConsumerDetector & SlowConsumerProducer state machine ------------------------------


def test_slow_consumer_detector_and_producer_state_machine() -> None:
    now = [10.0]
    det = SlowConsumerDetector(threshold_sec=5.0, clock=lambda: now[0])
    assert det.is_paused is False
    assert det.is_exceeded() is False

    # First pause starts clock; repeated pause is idempotent
    assert det.on_paused() is True
    now[0] += 3.0
    assert det.on_paused() is False
    assert det.elapsed_sec() == pytest.approx(3.0)
    assert det.is_exceeded() is False

    # Resume resets state before 5s
    assert det.on_resumed() is True
    assert det.is_paused is False
    assert det.is_exceeded() is False

    # New pause sustained for 5s exceeds threshold
    assert det.on_paused() is True
    now[0] += 4.9
    assert det.is_exceeded() is False
    now[0] += 0.2
    assert det.is_exceeded() is True

    # SlowConsumerProducer with fake Twisted reactor callLater
    class _FakeCall:
        def __init__(self, fn: Any) -> None:
            self.fn = fn
            self.cancelled = False

        def active(self) -> bool:
            return not self.cancelled

        def cancel(self) -> None:
            self.cancelled = True

        def fire(self) -> None:
            if not self.cancelled:
                self.cancelled = True
                self.fn()

    scheduled: list[tuple[float, _FakeCall]] = []

    def _call_later(delay: float, fn: Any) -> _FakeCall:
        call = _FakeCall(fn)
        scheduled.append((delay, call))
        return call

    class _FakeProtocol:
        def __init__(self) -> None:
            self.closed: list[tuple[int, str]] = []
            self.dropped: list[bool] = []

        def serverClose(self, code: int | None = None, reason: str | None = None) -> None:
            self.closed.append((int(code or 0), str(reason or "")))

        def dropConnection(self, abort: bool = False) -> None:
            self.dropped.append(abort)

    proto = _FakeProtocol()
    producer = SlowConsumerProducer(
        proto,
        call_later=_call_later,
        threshold_sec=5.0,
        abort_grace_sec=0.5,
        clock=lambda: now[0],
    )
    assert verifyObject(IPushProducer, producer)

    # Pause then resume cancels timer -> no close
    producer.pauseProducing()
    assert len(scheduled) == 1 and scheduled[0][0] == 5.0
    producer.pauseProducing()  # idempotent: does not schedule a second timer
    assert len(scheduled) == 1
    producer.resumeProducing()
    assert scheduled[0][1].cancelled is True
    assert proto.closed == []

    # Pause and hold until timer fires -> 4503 close + grace -> dropConnection(abort=True)
    producer.pauseProducing()
    assert len(scheduled) == 2
    scheduled[1][1].fire()
    assert proto.closed == [(CLOSE_SLOW_CONSUMER, "slow_consumer")]
    assert len(scheduled) == 3 and scheduled[2][0] == 0.5
    scheduled[2][1].fire()
    assert proto.dropped == [True]


# --- Settings validation & Daphne/Twisted contract pins -------------------------------------


def test_rt_settings_range_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_name, min_v, max_v, default in (
        ("RT_DRAIN_TIMEOUT_SEC", 0, 60, "10"),
        ("RT_SEND_BUFFER_LIMIT_BYTES", 4096, 4194304, "65536"),
    ):
        monkeypatch.setenv(env_name, str(min_v))
        assert _parse_int_range(env_name, default, min_value=min_v, max_value=max_v) == min_v
        monkeypatch.setenv(env_name, str(max_v))
        assert _parse_int_range(env_name, default, min_value=min_v, max_value=max_v) == max_v

        for bad in (str(min_v - 1), str(max_v + 1), "notanint"):
            monkeypatch.setenv(env_name, bad)
            with pytest.raises(ImproperlyConfigured):
                _parse_int_range(env_name, default, min_value=min_v, max_value=max_v)


def test_daphne_twisted_autobahn_hooks_contract() -> None:
    """Guard against upstream Daphne/Autobahn/Twisted API drift used by config.daphne_server."""
    assert hasattr(daphne, "__version__")
    assert hasattr(CommandLineInterface, "server_class")
    assert hasattr(WebSocketProtocol, "sendCloseFrame")
    assert hasattr(WebSocketProtocol, "registerProducer")
    assert hasattr(WebSocketProtocol, "dropConnection")
    assert ConnectionDeny.SERVICE_UNAVAILABLE == 503
    assert hasattr(abstract.FileDescriptor, "bufferSize")
    assert is_valid_server_close_code(1000)
    assert is_valid_server_close_code(1009)
    assert is_valid_server_close_code(1011)
    assert is_valid_server_close_code(1012)
    assert is_valid_server_close_code(4503)
    assert not is_valid_server_close_code(1006)


# --- PR #37 Nit 4, 5, 6, 7 regressions ------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.django_db
async def test_draining_health_503_emits_no_django_request_error_and_drain_logs_warning(
    client: Client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nit 4: drain start logs 1 WARNING; draining health 503 emits 0 django.request ERRORs."""
    with caplog.at_level(logging.WARNING):
        remaining = await ws_runtime.drain(timeout_sec=0.05)
        assert remaining == 0

        r_mw = client.get("/api/v1/health")
        r_mw_head = client.head("/api/v1/health")
        r_view = client.get("/api/v1/health", HTTP_ORIGIN="http://localhost:5203")
        r_ready = client.get("/api/v1/health/ready")

    assert [r.status_code for r in (r_mw, r_mw_head, r_view, r_ready)] == [503, 503, 503, 503]
    drain_warns = [
        rec
        for rec in caplog.records
        if rec.name == "apps.common.ws.runtime"
        and rec.levelno == logging.WARNING
        and "realtime draining started" in rec.message
    ]
    assert len(drain_warns) == 1

    request_errs = [
        rec
        for rec in caplog.records
        if rec.name == "django.request" and rec.levelno >= logging.WARNING
    ]
    assert request_errs == []


@pytest.mark.asyncio
@pytest.mark.django_db
async def test_draining_health_503_async_client_emits_no_django_request_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nit (_has_been_logged): ASGI path health 503 during drain emits 0 django.request ERRORs."""
    async_client = AsyncClient()
    ws_runtime.set_draining(True)
    with caplog.at_level(logging.WARNING):
        r_mw = await async_client.get("/api/v1/health")
        r_view = await async_client.get("/api/v1/health", HTTP_ORIGIN="http://localhost:5203")
        r_ready = await async_client.get("/api/v1/health/ready")

    assert [r.status_code for r in (r_mw, r_view, r_ready)] == [503, 503, 503]
    request_errs = [
        rec
        for rec in caplog.records
        if rec.name == "django.request" and rec.levelno >= logging.WARNING
    ]
    assert request_errs == []


def test_draining_server_after_drain_logs_warning_on_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nit 5: DrainingServer._after_drain logs WARNING with exception type instead of swallowing."""
    from daphne.server import Server as BaseDaphneServer
    from twisted.internet import defer

    from config.daphne_server import DrainingServer

    fake_deferred: defer.Deferred[Any] = defer.Deferred()
    server = DrainingServer.__new__(DrainingServer)
    super_called: list[bool] = []

    def _fake_super_kill(_self: Any) -> str:
        super_called.append(True)
        return "killed"

    class _FakeLoop:
        def create_task(self, coro: Any) -> Any:
            coro.close()
            return "task"

    with (
        mock.patch.object(asyncio, "get_event_loop", return_value=_FakeLoop()),
        mock.patch.object(defer.Deferred, "fromFuture", return_value=fake_deferred),
        mock.patch.object(BaseDaphneServer, "kill_all_applications", _fake_super_kill),
        caplog.at_level(logging.WARNING, logger="config.daphne_server"),
    ):
        d = server.kill_all_applications()
        fake_deferred.errback(Failure(RuntimeError("drain exploded")))
        assert d.result == "killed"

    assert super_called == [True]
    warns = [r for r in caplog.records if "realtime draining failed (RuntimeError)" in r.message]
    assert len(warns) == 1


@pytest.mark.asyncio
async def test_unmatched_ws_route_rejected_before_accept_with_debug_log_and_no_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nit 6: Unknown WS paths close before accept (HTTP 403) with DEBUG log and 0 ERROR logs."""
    from config.asgi import application

    headers = [(b"origin", settings.DOMAIN.encode("ascii"))]
    with caplog.at_level(logging.DEBUG):
        for bad_path in ("/ws/golden-bell/abc/", "/ws/does-not-exist/"):
            comm = WebsocketCommunicator(application, bad_path, headers=headers)
            connected, _ = await comm.connect()
            assert connected is False
            await comm.disconnect()

    error_logs = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert error_logs == []
    debug_logs = [
        r
        for r in caplog.records
        if r.name == "config.asgi"
        and r.levelno == logging.DEBUG
        and "unmatched websocket path=" in r.message
    ]
    assert len(debug_logs) == 2


def test_importing_middleware_and_views_does_not_pull_twisted_or_channels() -> None:
    """Nit 7: middleware/views read draining state without importing twisted or channels."""
    backend_dir = Path(__file__).resolve().parents[3]
    script_mw = (
        "import os, sys; "
        "os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.test'; "
        "import apps.common.middleware; "
        "bad = [m for m in ('twisted', 'channels', 'daphne', 'apps.common.ws.runtime', "
        "'apps.common.ws.backpressure') if m in sys.modules]; "
        "assert not bad, f'unexpectedly imported: {bad}'"
    )
    proc_mw = subprocess.run(
        [sys.executable, "-c", script_mw],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_mw.returncode == 0, f"stdout={proc_mw.stdout}\nstderr={proc_mw.stderr}"

    script_views = (
        "import os, sys, django; "
        "os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.test'; "
        "django.setup(); "
        "before = {m for m in sys.modules if m == 'twisted' or m.startswith('twisted.')}; "
        "import apps.common.views; "
        "after = {m for m in sys.modules if m == 'twisted' or m.startswith('twisted.')}; "
        "bad = [m for m in ('apps.common.ws.runtime', 'apps.common.ws.backpressure', "
        "'apps.common.ws.base') if m in sys.modules] + sorted(after - before); "
        "assert not bad, f'unexpectedly imported by views: {bad}'"
    )
    proc_views = subprocess.run(
        [sys.executable, "-c", script_views],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_views.returncode == 0, f"stdout={proc_views.stdout}\nstderr={proc_views.stderr}"
