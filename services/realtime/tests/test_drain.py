"""Draining on shutdown: refuse new handshakes, close existing ones with 1012, leave the sum."""

import asyncio
import signal

import pytest
from redis.asyncio import Redis
from tests.conftest import expect_close, fast_config, send_json, wait_presence, ws_connect
from websockets.exceptions import InvalidStatus

from app.ws import lifecycle
from app.ws.codes import CloseCode
from app.ws.lifecycle import install_sigterm_drain
from campus_common.redis import PRESENCE_INSTANCES_KEY, presence_inst_key


async def test_drain_refuses_new_and_closes_existing(server_factory, redis: Redis) -> None:
    config = fast_config(drain_spread_sec=0.3, drain_timeout_sec=3.0)
    async with server_factory(config=config, instance_id="rt-test-a") as srv:
        clients = [await ws_connect(srv.url()) for _ in range(3)]
        await send_json(clients[0], {"type": "move", "building_slug": "os"})
        await wait_presence(clients[0], lambda m: m["total"] == 3)

        drain = asyncio.create_task(srv.runtime.drain())
        await asyncio.sleep(0)  # draining flag is set synchronously at the start
        assert srv.runtime.manager.draining
        with pytest.raises(InvalidStatus) as excinfo:
            await ws_connect(srv.url())
        assert excinfo.value.response.status_code == 503

        for ws in clients:
            assert await expect_close(ws) == (CloseCode.SERVER_RESTART, "server_restart")
        await drain
        assert srv.runtime.manager.count() == 0
        assert srv.runtime.stats.rejected["draining"] == 1
        assert srv.runtime.stats.closed["server_restart"] == 3
        # left the sum at once instead of waiting for the window
        assert await redis.zscore(PRESENCE_INSTANCES_KEY, "rt-test-a") is None
        assert await redis.exists(presence_inst_key("rt-test-a")) == 0


async def test_uvicorn_shutdown_still_closes_with_1012(server_factory) -> None:
    """Without the SIGTERM hook (e.g. SIGINT) uvicorn's own shutdown sends 1012."""
    async with server_factory() as srv:
        ws = await ws_connect(srv.url())
        await wait_presence(ws, lambda m: m["total"] == 1)
        stopping = asyncio.create_task(srv.stop())
        code, _reason = await expect_close(ws)
        assert code == CloseCode.SERVER_RESTART
        await stopping


async def test_sigterm_hook_drains_then_hands_over() -> None:
    order: list[str] = []
    handed_over = asyncio.Event()

    def previous(signum, frame) -> None:  # stands in for uvicorn's handle_exit
        order.append("previous")
        handed_over.set()

    async def drain() -> None:
        order.append("drain start")
        await asyncio.sleep(0.05)
        order.append("drain end")

    original = signal.signal(signal.SIGTERM, previous)
    try:
        uninstall = install_sigterm_drain(asyncio.get_running_loop(), drain)
        try:
            signal.raise_signal(signal.SIGTERM)
            async with asyncio.timeout(3):
                await handed_over.wait()
            assert order == ["drain start", "drain end", "previous"]
        finally:
            uninstall()
        assert signal.getsignal(signal.SIGTERM) is previous
    finally:
        signal.signal(signal.SIGTERM, original)


async def test_sigterm_handler_only_hands_over_and_logs_on_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Logging (stdout) is not reentrant: nothing may be logged in signal context."""
    logged: list[str] = []
    monkeypatch.setattr(lifecycle.logger, "info", lambda msg, *a, **k: logged.append(msg))
    handed_over = asyncio.Event()

    def previous(signum, frame) -> None:
        handed_over.set()

    async def drain() -> None:
        logged.append("drain")

    original = signal.signal(signal.SIGTERM, previous)
    try:
        uninstall = install_sigterm_drain(asyncio.get_running_loop(), drain)
        try:
            handler = signal.getsignal(signal.SIGTERM)
            assert callable(handler) and handler is not previous
            handler(signal.SIGTERM, None)  # what the interpreter runs on SIGTERM
            assert logged == []  # the handler itself neither logged nor drained
            async with asyncio.timeout(3):
                await handed_over.wait()
            assert logged == ["SIGTERM received: draining before shutdown", "drain"]
        finally:
            uninstall()
    finally:
        signal.signal(signal.SIGTERM, original)
