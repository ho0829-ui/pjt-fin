"""F-RT Campus Presence WebSocket tests (`/ws/campus/`, D42, D60)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import override_settings

from apps.campus import consumers as campus_consumers
from apps.campus import presence as campus_presence_mod
from apps.campus.presence import (
    BuildingSlugs,
    CampusPresence,
    campus_presence,
    presence_inst_key,
    presence_instances_key,
)
from apps.common.redis import close_async_redis, delete_by_prefix, get_redis
from apps.common.ws.runtime import ws_runtime
from config.asgi import application

_REAL_GET_MODEL = campus_presence_mod.django_apps.get_model


def _get_model_without_building(
    app_label: str,
    model_name: str | None = None,
    *args: Any,
    **kwargs: Any,
) -> Any:
    if app_label == "campus" and (model_name or "").lower() == "building":
        raise LookupError("campus.Building not installed")
    return _REAL_GET_MODEL(app_label, model_name, *args, **kwargs)


@pytest.fixture(autouse=True)
def _clean_campus_ws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    ws_runtime.reset_for_tests()
    campus_presence.reset_for_tests()
    # Keep non-DB presence WS tests independent of whether campus.Building model exists (D62).
    monkeypatch.setattr(
        campus_presence_mod.django_apps,
        "get_model",
        _get_model_without_building,
    )
    yield
    campus_presence.reset_for_tests()
    ws_runtime.reset_for_tests()
    delete_by_prefix(prefix)


def _headers(origin: bytes | None = None, xff: bytes | None = None) -> list[tuple[bytes, bytes]]:
    hdrs: list[tuple[bytes, bytes]] = [
        (b"origin", origin if origin is not None else settings.DOMAIN.encode("ascii"))
    ]
    if xff is not None:
        hdrs.append((b"x-forwarded-for", xff))
    return hdrs


async def _drain(comm: WebsocketCommunicator, timeout: float = 0.25) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    while True:
        if await comm.receive_nothing(timeout=timeout):
            return frames
        frame = await comm.receive_output()
        frames.append(frame)
        if frame["type"] == "websocket.close":
            return frames


def _close_codes(frames: list[dict[str, Any]]) -> list[int]:
    return [int(f["code"]) for f in frames if f["type"] == "websocket.close"]


# --- Campus presence connect, move, ping, and cleanup ---------------------------------------


@pytest.mark.asyncio
async def test_campus_presence_connect_move_unknown_slug_and_cleanup() -> None:
    try:
        c1 = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
        ok, _ = await c1.connect()
        assert ok is True

        # Immediate presence on connect
        first = await c1.receive_json_from()
        assert first == {"type": "presence", "counts": {}, "total": 1}

        # Valid move -> counted on next tick (0-count buildings omitted)
        await c1.send_json_to({"type": "move", "building_slug": "os"})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        msg1 = await c1.receive_json_from()
        assert msg1 == {"type": "presence", "counts": {"os": 1}, "total": 1}

        # Second client connects, moves to network, then unknown well-formed slug -> outside (null)
        c2 = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
        assert (await c2.connect())[0] is True
        init2 = await c2.receive_json_from()
        assert init2["type"] == "presence"

        await c2.send_json_to({"type": "move", "building_slug": "network"})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        m1 = await c1.receive_json_from()
        m2 = await c2.receive_json_from()
        assert m1 == {"type": "presence", "counts": {"os": 1, "network": 1}, "total": 2}
        assert m2 == m1

        # Unknown well-formed slug -> counted outside, connection stays open
        await c2.send_json_to({"type": "move", "building_slug": "future-building-99"})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        m1b = await c1.receive_json_from()
        assert m1b == {"type": "presence", "counts": {"os": 1}, "total": 2}
        await c2.receive_json_from()

        # Explicit null -> outside
        await c1.send_json_to({"type": "move", "building_slug": None})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        m1c = await c1.receive_json_from()
        assert m1c == {"type": "presence", "counts": {}, "total": 2}
        await c2.receive_json_from()

        # ping sends no reply and keeps connection open
        await c1.send_json_to({"type": "ping"})
        assert await c1.receive_nothing(timeout=0.15) is True

        # Redis TTL <= 10s while connected
        r = get_redis()
        inst_key = presence_inst_key(campus_presence.instance_id)
        assert 0 < r.pttl(inst_key) <= 10_000
        assert r.zscore(presence_instances_key(), campus_presence.instance_id) is not None

        # Disconnect c1 -> total drops to 1
        await c1.disconnect()
        await campus_presence.tick()
        m2_after = await c2.receive_json_from()
        assert m2_after == {"type": "presence", "counts": {}, "total": 1}

        # Last connection disconnects -> own Redis keys removed and loops stopped
        await c2.disconnect()
        await asyncio.sleep(0.05)
        assert campus_presence.count() == 0
        assert campus_presence._tick_task is None
        assert campus_presence._refresh_task is None
        assert r.exists(inst_key) == 0
        assert r.zscore(presence_instances_key(), campus_presence.instance_id) is None
        assert ws_runtime.active_count() == 0
        assert dict(ws_runtime._ip_counts) == {}
    finally:
        await close_async_redis()


# --- Campus guards: Origin, 1KiB boundary, malformed move/frames, burst 4429, idle 4408 -----


@pytest.mark.asyncio
async def test_campus_origin_rejection_and_protocol_guards() -> None:
    try:
        # Disallowed origin -> rejected before accept
        bad_origin = WebsocketCommunicator(
            application, "/ws/campus/", headers=_headers(origin=b"https://evil.example")
        )
        assert (await bad_origin.connect())[0] is False
        await bad_origin.disconnect()

        # 1024 bytes passes, 1025 bytes -> 1009
        c_size = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
        assert (await c_size.connect())[0] is True
        await c_size.receive_json_from()

        prefix = '{"type":"ping","p":"'
        suffix = '"}'
        exact_1024 = prefix + ("x" * (1024 - len(prefix) - len(suffix))) + suffix
        assert len(exact_1024.encode("utf-8")) == 1024
        await c_size.send_to(text_data=exact_1024)
        assert await c_size.receive_nothing(timeout=0.1) is True

        over_1025 = prefix + ("x" * (1025 - len(prefix) - len(suffix))) + suffix
        assert len(over_1025.encode("utf-8")) == 1025
        await c_size.send_to(text_data=over_1025)
        assert _close_codes(await _drain(c_size)) == [1009]
        await c_size.disconnect()

        # Malformed frames & invalid move slugs -> 4400
        bad_cases: list[tuple[str, Any]] = [
            ("bytes", b"\x01\x02"),
            ("text", "{not-json"),
            ("text", "[1,2,3]"),
            ("text", json.dumps({"type": "answer"})),
            ("text", json.dumps({"type": "move"})),  # missing building_slug
            ("text", json.dumps({"type": "move", "building_slug": "UPPER"})),
            ("text", json.dumps({"type": "move", "building_slug": "-leading-dash"})),
            ("text", json.dumps({"type": "move", "building_slug": "a" * 65})),
            ("text", json.dumps({"type": "move", "building_slug": 123})),
        ]
        for kind, payload in bad_cases:
            comm = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
            assert (await comm.connect())[0] is True
            await comm.receive_json_from()
            if kind == "bytes":
                await comm.send_to(bytes_data=payload)
            else:
                await comm.send_to(text_data=payload)
            assert _close_codes(await _drain(comm)) == [4400]
            await comm.disconnect()

        # Burst 10 pass, 11th -> 4429
        c_rate = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
        assert (await c_rate.connect())[0] is True
        await c_rate.receive_json_from()
        for _ in range(10):
            await c_rate.send_json_to({"type": "ping"})
        assert await c_rate.receive_nothing(timeout=0.1) is True
        await c_rate.send_json_to({"type": "ping"})
        assert _close_codes(await _drain(c_rate)) == [4429]
        await c_rate.disconnect()

        # Idle timeout 4408 and ping extension
        with mock.patch.object(campus_consumers, "IDLE_TIMEOUT_SEC", 0.08):
            c_ext = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
            assert (await c_ext.connect())[0] is True
            await c_ext.receive_json_from()
            # Keep alive with pings every 0.04s past the 0.08s window
            for _ in range(3):
                await asyncio.sleep(0.04)
                await c_ext.send_json_to({"type": "ping"})
            assert await c_ext.receive_nothing(timeout=0.03) is True
            # Now stay idle -> closes 4408
            assert _close_codes(await _drain(c_ext, timeout=0.25)) == [4408]
            await c_ext.disconnect()
    finally:
        await close_async_redis()


@pytest.mark.asyncio
async def test_campus_ip_limit_respects_trusted_proxy_hops() -> None:
    try:
        with override_settings(RT_MAX_CONNECTIONS_PER_IP=1, TRUSTED_PROXY_HOPS=1):
            c1 = WebsocketCommunicator(
                application, "/ws/campus/", headers=_headers(xff=b"198.51.100.10")
            )
            assert (await c1.connect())[0] is True
            await c1.receive_json_from()

            # Same resolved IP -> 4429
            c1_dup = WebsocketCommunicator(
                application, "/ws/campus/", headers=_headers(xff=b"198.51.100.10")
            )
            assert (await c1_dup.connect())[0] is True
            assert _close_codes(await _drain(c1_dup)) == [4429]
            await c1_dup.disconnect()

            # Different resolved IP -> succeeds
            c2 = WebsocketCommunicator(
                application, "/ws/campus/", headers=_headers(xff=b"198.51.100.11")
            )
            assert (await c2.connect())[0] is True
            await c2.receive_json_from()

            await c1.disconnect()
            await c2.disconnect()
            await asyncio.sleep(0.05)
            assert dict(ws_runtime._ip_counts) == {}
    finally:
        await close_async_redis()


# --- Multi-instance aggregation, stale pruning, Redis outage resilience, and slug loader ----


@pytest.mark.asyncio
async def test_campus_two_instances_sum_prune_stale_and_survive_redis_outage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        slugs = BuildingSlugs(loader=lambda: asyncio.sleep(0, result=["os", "network"]))
        await slugs.refresh()

        p_a = CampusPresence(instance_id="srvA-1-aaaaaaaa", slugs=slugs, window_ms=500)
        p_b = CampusPresence(instance_id="srvB-2-bbbbbbbb", slugs=slugs, window_ms=500)

        class _StubConsumer:
            def __init__(self, building: str | None) -> None:
                self.building = building
                self.closed = False
                self.sent: list[dict[str, Any]] = []

            async def send_encoded(self, text: str) -> None:
                self.sent.append(json.loads(text))

        a1, a2 = _StubConsumer("os"), _StubConsumer(None)
        b1, b2 = _StubConsumer("os"), _StubConsumer("network")
        p_a._consumers.update({a1, a2})
        p_b._consumers.update({b1, b2})

        res_a = await p_a.tick()
        assert res_a == ({"os": 1}, 2, 1)
        res_b = await p_b.tick()
        assert res_b == ({"os": 2, "network": 1}, 4, 2)
        assert b1.sent[-1] == {"type": "presence", "counts": {"os": 2, "network": 1}, "total": 4}

        # Let srvA expire past window_ms=500 -> srvB drops srvA and prunes ZSET
        await asyncio.sleep(0.65)
        res_b2 = await p_b.tick()
        assert res_b2 == ({"os": 1, "network": 1}, 2, 1)
        r = get_redis()
        assert r.zrange(presence_instances_key(), 0, -1) == ["srvB-2-bbbbbbbb"]

        # Redis failure keeps connections alive, logs warning once, resends last snapshot
        with (
            caplog.at_level("WARNING", logger="apps.campus.presence"),
            mock.patch.object(p_b, "publish_and_sum", side_effect=OSError("redis down")),
        ):
            assert await p_b.tick() is None
            assert await p_b.tick() is None
        warn_msgs = [rec for rec in caplog.records if "campus presence tick failed" in rec.message]
        assert len(warn_msgs) == 1
        assert b1.sent[-1] == {"type": "presence", "counts": {"os": 1, "network": 1}, "total": 2}

        # Recovery resumes normal aggregation
        res_rec = await p_b.tick()
        assert res_rec == ({"os": 1, "network": 1}, 2, 1)

        await p_b.remove_self()
        assert r.exists(presence_inst_key("srvB-2-bbbbbbbb")) == 0
    finally:
        await close_async_redis()


@pytest.mark.asyncio
async def test_building_slugs_yaml_fallback_failure_retention_and_missing_warning(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # 1. Default loader falls back to content/_buildings.yaml when campus.Building is absent
    with mock.patch.object(
        campus_presence_mod.django_apps,
        "get_model",
        side_effect=LookupError("campus.Building not installed"),
    ):
        bs_default = BuildingSlugs()
        assert bs_default.resolve("os") is None  # before first load -> all outside
        assert await bs_default.refresh() is True
        assert bs_default.resolve("os") == "os"
        assert bs_default.resolve("control-room") == "control-room"
        assert bs_default.resolve("nonexistent") is None

    # 2. Refresh failure keeps previous list and logs warning only once
    state = {"fail": False}

    async def _flaky() -> list[str]:
        if state["fail"]:
            raise RuntimeError("db timeout")
        return ["os", "db"]

    bs = BuildingSlugs(loader=_flaky)
    assert await bs.refresh() is True
    assert bs.resolve("db") == "db"

    state["fail"] = True
    with caplog.at_level("WARNING", logger="apps.campus.presence"):
        assert await bs.refresh() is False
        assert await bs.refresh() is False
    assert bs.resolve("db") == "db"  # previous list retained
    warns = [r for r in caplog.records if "building slugs refresh failed" in r.message]
    assert len(warns) == 1

    # 3. Missing YAML path -> warns once, all slugs resolve to None
    caplog.clear()
    with (
        mock.patch.object(
            campus_presence_mod.django_apps,
            "get_model",
            side_effect=LookupError("campus.Building not installed"),
        ),
        override_settings(CAMPUS_BUILDINGS_YAML=str(tmp_path / "does_not_exist.yaml")),
        caplog.at_level("WARNING", logger="apps.campus.presence"),
    ):
        bs_missing = BuildingSlugs()
        assert await bs_missing.refresh() is False
        assert await bs_missing.refresh() is False
        assert bs_missing.resolve("os") is None
    warns2 = [r for r in caplog.records if "building slugs refresh failed" in r.message]
    assert len(warns2) == 1


@pytest.mark.asyncio
async def test_default_slug_loader_model_fallback_and_source_transition_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """D62 (M1): no model -> YAML, model+0 rows -> YAML, model+rows -> DB; INFO once per change."""
    caplog.set_level("INFO", logger="apps.campus.presence")

    def _source_logs() -> list[str]:
        return [
            rec.message
            for rec in caplog.records
            if rec.message.startswith("campus building slugs source=")
        ]

    # 1. Model absent -> YAML fallback (logs once across repeated calls)
    with mock.patch.object(
        campus_presence_mod.django_apps,
        "get_model",
        side_effect=LookupError("campus.Building not installed"),
    ):
        slugs_no_model_1 = await campus_presence_mod.default_slug_loader()
        slugs_no_model_2 = await campus_presence_mod.default_slug_loader()
    assert "os" in slugs_no_model_1
    assert "control-room" in slugs_no_model_1
    assert slugs_no_model_1 == slugs_no_model_2
    assert len(_source_logs()) == 1
    assert "source=yaml:no_model" in _source_logs()[-1]

    # 2. Model present with 0 rows -> YAML fallback (logs once on state change)
    empty_model = mock.MagicMock()
    empty_model.objects.values_list.return_value = []
    with mock.patch.object(
        campus_presence_mod.django_apps,
        "get_model",
        return_value=empty_model,
    ):
        slugs_empty_1 = await campus_presence_mod.default_slug_loader()
        slugs_empty_2 = await campus_presence_mod.default_slug_loader()
    assert slugs_empty_1 == slugs_no_model_1
    assert slugs_empty_2 == slugs_no_model_1
    assert len(_source_logs()) == 2
    assert "source=yaml:empty_db" in _source_logs()[-1]

    # 3. Model present with >= 1 rows -> DB list (logs once on state change)
    populated_model = mock.MagicMock()
    populated_model.objects.values_list.return_value = ["os", "db"]
    with mock.patch.object(
        campus_presence_mod.django_apps,
        "get_model",
        return_value=populated_model,
    ):
        slugs_db_1 = await campus_presence_mod.default_slug_loader()
        slugs_db_2 = await campus_presence_mod.default_slug_loader()
    assert slugs_db_1 == ["os", "db"]
    assert slugs_db_2 == ["os", "db"]
    assert len(_source_logs()) == 3
    assert "source=db" in _source_logs()[-1]

    # 4. DB drops back to 0 rows -> returns to YAML fallback (logs once on transition)
    with mock.patch.object(
        campus_presence_mod.django_apps,
        "get_model",
        return_value=empty_model,
    ):
        slugs_back = await campus_presence_mod.default_slug_loader()
    assert slugs_back == slugs_no_model_1
    assert len(_source_logs()) == 4
    assert "source=yaml:empty_db" in _source_logs()[-1]


# --- PR #37 review regressions: M1 (crash/cancel cleanup), L1 (blackhole), L4 (slugs) -------


@pytest.mark.asyncio
async def test_campus_consumer_crash_and_cancel_cleanup_and_immediate_drain() -> None:
    """M1: CampusPresenceConsumer uses no channel layer and cleans up on exception or cancel."""
    assert campus_consumers.CampusPresenceConsumer.channel_layer_alias is None
    try:
        for mode in ("exception", "cancel"):
            connected = asyncio.Event()
            trigger = asyncio.Event()
            sent: list[dict[str, Any]] = []

            async def _receive(
                *,
                _mode: str = mode,
                _connected: asyncio.Event = connected,
                _trigger: asyncio.Event = trigger,
            ) -> dict[str, Any]:
                if not _connected.is_set():
                    _connected.set()
                    return {"type": "websocket.connect"}
                await _trigger.wait()
                if _mode == "exception":
                    raise RuntimeError("simulated transport failure without disconnect")
                await asyncio.sleep(60)
                return {"type": "websocket.disconnect", "code": 1006}

            async def _send(msg: dict[str, Any], *, _sent: list[dict[str, Any]] = sent) -> None:
                _sent.append(msg)

            scope: dict[str, Any] = {
                "type": "websocket",
                "path": "/ws/campus/",
                "headers": _headers(),
                "client": ("127.0.0.1", 55001),
            }
            consumer = campus_consumers.CampusPresenceConsumer.as_asgi()
            task = asyncio.create_task(consumer(scope, _receive, _send))
            await asyncio.wait_for(connected.wait(), timeout=2.0)
            await asyncio.sleep(0.05)

            assert ws_runtime.active_count() == 1
            assert ws_runtime.ip_count("127.0.0.1") == 1
            assert campus_presence.count() == 1

            if mode == "exception":
                trigger.set()
                with pytest.raises(RuntimeError, match="simulated transport failure"):
                    await task
            else:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

            assert ws_runtime.active_count() == 0
            assert dict(ws_runtime._ip_counts) == {}
            assert campus_presence.count() == 0

        # Subsequent drain finishes immediately with 0 remaining connections
        t0 = time.monotonic()
        remaining = await ws_runtime.drain(timeout_sec=2.0)
        assert remaining == 0
        assert time.monotonic() - t0 < 0.5
    finally:
        await close_async_redis()


@pytest.mark.asyncio
async def test_campus_presence_broadcast_interval_under_redis_blackhole(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """L1: Presence broadcasts stay <= 1.5s apart even when Redis calls hang indefinitely."""
    try:
        slugs = BuildingSlugs(loader=lambda: asyncio.sleep(0, result=["os"]))
        await slugs.refresh()
        presence = CampusPresence(
            instance_id="blackhole-test-inst",
            slugs=slugs,
            tick_interval_sec=1.0,
            redis_timeout_sec=0.8,
        )

        class _RecordingConsumer:
            def __init__(self) -> None:
                self.building: str | None = "os"
                self.closed = False
                self.times: list[float] = []
                self.payloads: list[dict[str, Any]] = []

            async def send_encoded(self, text: str) -> None:
                self.times.append(time.monotonic())
                self.payloads.append(json.loads(text))

        client = _RecordingConsumer()
        await presence.register(client)
        # Seed initial snapshot with one healthy tick before blackhole
        await presence.tick()
        assert len(client.times) == 1
        assert client.payloads[-1] == {"type": "presence", "counts": {"os": 1}, "total": 1}

        async def _hang() -> tuple[dict[str, int], int, int]:
            await asyncio.sleep(30.0)
            return {}, 0, 0

        with (
            caplog.at_level("WARNING", logger="apps.campus.presence"),
            mock.patch.object(presence, "publish_and_sum", side_effect=_hang),
        ):
            # Wait across ~3 tick cycles while Redis hangs
            await asyncio.sleep(3.3)

        await presence.unregister(client)
        assert len(client.times) >= 4
        gaps = [b - a for a, b in zip(client.times, client.times[1:], strict=False)]
        assert all(gap < 1.5 for gap in gaps), f"presence gaps exceeded 1.5s: {gaps}"
        warns = [r for r in caplog.records if "campus presence tick failed" in r.message]
        assert len(warns) == 1
    finally:
        await close_async_redis()


@pytest.mark.asyncio
async def test_campus_concurrent_connects_do_not_block_on_slow_slug_loader_and_db_uses_helper() -> (
    None
):
    """L4: 10 concurrent connects get presence immediately while loader hangs; move works after."""
    calls = 0
    release = asyncio.Event()

    async def _slow_loader() -> list[str]:
        nonlocal calls
        calls += 1
        await release.wait()
        return ["os", "network"]

    orig_slugs = campus_presence.slugs
    campus_presence.slugs = BuildingSlugs(loader=_slow_loader, load_timeout_sec=5.0)
    comms: list[WebsocketCommunicator] = []
    try:
        t0 = time.monotonic()

        async def _connect_one() -> tuple[WebsocketCommunicator, dict[str, Any]]:
            c = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
            ok, _ = await c.connect()
            assert ok is True
            first = await asyncio.wait_for(c.receive_json_from(), timeout=1.0)
            return c, first

        results = await asyncio.gather(*(_connect_one() for _ in range(10)))
        elapsed = time.monotonic() - t0
        comms = [c for c, _ in results]
        assert elapsed < 1.0, f"10 connects blocked on slug loader: {elapsed:.2f}s"
        assert all(msg["type"] == "presence" for _, msg in results)
        await asyncio.sleep(0.02)
        assert calls == 1  # Started only once for the process

        # Before load completes, move resolves to outside (None)
        await comms[0].send_json_to({"type": "move", "building_slug": "os"})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        before_msg = await comms[0].receive_json_from()
        assert before_msg == {"type": "presence", "counts": {}, "total": 10}
        for c in comms[1:]:
            await c.receive_json_from()

        # Once loader succeeds, move reflects on tick
        release.set()
        if campus_presence.slugs._initial_task is not None:
            await campus_presence.slugs._initial_task
        await comms[1].send_json_to({"type": "move", "building_slug": "network"})
        await asyncio.sleep(0.02)
        await campus_presence.tick()
        after_msg = await comms[0].receive_json_from()
        assert after_msg == {"type": "presence", "counts": {"os": 1, "network": 1}, "total": 10}
        for c in comms[1:]:
            await c.receive_json_from()

        # Verify DB path invokes channels.db.database_sync_to_async
        fake_model = mock.MagicMock()
        fake_model.objects.values_list.return_value = ["os", "db"]
        with (
            mock.patch.object(
                campus_presence_mod.django_apps, "get_model", return_value=fake_model
            ),
            mock.patch.object(
                campus_presence_mod,
                "database_sync_to_async",
                wraps=campus_presence_mod.database_sync_to_async,
            ) as spy_db,
        ):
            loaded = await campus_presence_mod.default_slug_loader()
            assert loaded == ["os", "db"]
            spy_db.assert_called_once()
    finally:
        for c in comms:
            await c.disconnect()
        campus_presence.slugs.reset()
        campus_presence.slugs = orig_slugs
        await close_async_redis()


@pytest.mark.asyncio
async def test_campus_slug_retry_during_churn_and_switches_to_60s_after_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """F-RT followup: failed initial slug load retries every SLUG_RETRY_SEC (5s) under churn."""
    assert campus_presence_mod.SLUG_RETRY_SEC == 5.0
    now = [100.0]
    calls = 0
    in_flight = 0
    max_in_flight = 0
    gate = asyncio.Event()
    gate.set()

    async def _flaky_loader() -> list[str]:
        nonlocal calls, in_flight, max_in_flight
        calls += 1
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            await gate.wait()
            if calls <= 2:
                raise OSError("temporary db blip")
            return ["os", "network"]
        finally:
            in_flight -= 1

    slugs = BuildingSlugs(
        loader=_flaky_loader,
        load_timeout_sec=2.0,
        retry_interval_sec=5.0,
        clock=lambda: now[0],
    )
    presence = CampusPresence(
        instance_id="slug-retry-inst",
        slugs=slugs,
        building_refresh_sec=60.0,
        tick_interval_sec=60.0,
    )

    class _DummyConsumer:
        def __init__(self, building: str | None = "os") -> None:
            self.building = building
            self.closed = False

        async def send_encoded(self, _text: str) -> None:
            return None

    with caplog.at_level("WARNING", logger="apps.campus.presence"):
        # 1. Connect #1 -> attempt 1 fails; disconnect stops loops (< 60s churn)
        c1 = _DummyConsumer("os")
        await presence.register(c1)
        assert slugs._initial_task is not None
        await slugs._initial_task
        assert calls == 1
        assert slugs.slugs is None
        assert presence.local_fields() == {"_total": 1}
        await presence.unregister(c1)

        # 2. Churn within < 5s cooldown must NOT trigger another load
        for dt in (1.0, 2.0, 1.5):
            now[0] += dt
            cx = _DummyConsumer("os")
            await presence.register(cx)
            await asyncio.sleep(0.01)
            await presence.unregister(cx)
        assert calls == 1

        # 3. Past 5s -> attempt 2 triggers (fails, no duplicate warning!)
        now[0] += 1.0  # total +5.5s since failure
        c2 = _DummyConsumer("os")
        await presence.register(c2)
        assert slugs._initial_task is not None
        await slugs._initial_task
        assert calls == 2
        assert slugs.slugs is None
        await presence.unregister(c2)

        # 4. Past another 5s -> attempt 3 succeeds; single-flight guard verified too
        now[0] += 5.1
        gate.clear()
        c3 = _DummyConsumer("os")
        await presence.register(c3)
        # Concurrent ensure_loaded + refresh (both same-tick and mid-flight) -> still 1 active
        await slugs.ensure_loaded()
        assert await slugs.refresh() is False
        await asyncio.sleep(0)
        await slugs.ensure_loaded()
        assert await slugs.refresh() is False
        gate.set()
        assert slugs._initial_task is not None
        await slugs._initial_task
        assert calls == 3
        assert max_in_flight == 1
        assert slugs.slugs == frozenset({"os", "network"})
        assert presence.local_fields() == {"_total": 1, "os": 1}
        await presence.unregister(c3)

    warns = [r for r in caplog.records if "building slugs refresh failed" in r.message]
    assert len(warns) == 1

    # 5. _refresh_loop uses retry_interval_sec while unloaded, then building_refresh_sec (60s)
    sleeps: list[float] = []
    loop_calls = 0

    async def _succeed_on_second() -> list[str]:
        nonlocal loop_calls
        loop_calls += 1
        if loop_calls == 1:
            raise OSError("still down")
        return ["os"]

    slugs2 = BuildingSlugs(loader=_succeed_on_second, retry_interval_sec=5.0)
    presence2 = CampusPresence(
        instance_id="slug-loop-inst",
        slugs=slugs2,
        building_refresh_sec=60.0,
        tick_interval_sec=60.0,
    )
    presence2._consumers.add(_DummyConsumer("os"))

    async def _fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        if len(sleeps) >= 3:
            presence2._consumers.clear()

    with mock.patch.object(asyncio, "sleep", side_effect=_fake_sleep):
        await presence2._refresh_loop()

    assert sleeps == [5.0, 5.0, 60.0]
    assert slugs2.slugs == frozenset({"os"})
    await close_async_redis()
