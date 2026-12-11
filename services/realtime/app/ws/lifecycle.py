"""Instance id, the 1-second tick loop, and draining on SIGTERM.

The tick loop is the only periodic loop besides the building list refresh; golden bell
progression never uses a timer (services/realtime/CLAUDE.md).
"""

import asyncio
import logging
import secrets
import signal
import threading
from collections.abc import Awaitable, Callable
from types import FrameType
from typing import Any

logger = logging.getLogger(__name__)

TickHook = Callable[[], Awaitable[None]]


def new_instance_id() -> str:
    """Fresh per process start: replicas and ``--workers`` differ, and a restarted process never
    overwrites the stale entry of the one it replaces (that entry expires by TTL instead)."""
    return f"rt-{secrets.token_hex(6)}"


async def run_ticker(interval_sec: float, hooks: list[TickHook]) -> None:
    """Call ``hooks`` every ``interval_sec`` at a fixed rate; one failing hook never stops it."""
    loop = asyncio.get_running_loop()
    next_at = loop.time()
    while True:
        for hook in hooks:
            try:
                await hook()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("tick hook failed")
        next_at += interval_sec
        delay = next_at - loop.time()
        if delay < 0:  # a slow tick: skip the missed slots instead of bursting
            next_at = loop.time()
            delay = 0
        await asyncio.sleep(delay)


SignalHandler = Callable[[int, FrameType | None], Any]


def install_sigterm_drain(
    loop: asyncio.AbstractEventLoop,
    drain: Callable[[], Awaitable[Any]],
) -> Callable[[], None]:
    """Wrap the current SIGTERM handler (uvicorn's) so SIGTERM drains first, then exits.

    First SIGTERM: run ``drain`` on ``loop``, then call the previous handler (uvicorn stops
    listening and shuts down). A second SIGTERM goes straight to the previous handler.
    Only possible on the main thread; elsewhere (TestClient) nothing is installed. Returns an
    uninstall function.
    """
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    previous = signal.getsignal(signal.SIGTERM)
    started = False
    running: set[asyncio.Task[None]] = set()  # keep a reference until the drain ends

    def call_previous(signum: int, frame: FrameType | None) -> None:
        if callable(previous):
            previous(signum, frame)
        else:  # SIG_DFL / SIG_IGN: fall back to the default action
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            signal.raise_signal(signal.SIGTERM)

    async def drain_then_exit(signum: int) -> None:
        # Logged here, on the loop — never in the signal handler: logging/stdout are not
        # reentrant (a SIGTERM during a write → "reentrant call inside BufferedWriter").
        logger.info("SIGTERM received: draining before shutdown")
        try:
            await drain()
        except Exception:
            logger.exception("drain failed")
        finally:
            call_previous(signum, None)

    def handler(signum: int, frame: FrameType | None) -> None:
        # Signal context: only set the flag and hand over to the loop (no logging, no I/O).
        nonlocal started
        if started:
            call_previous(signum, frame)
            return
        started = True

        def start() -> None:
            task = loop.create_task(drain_then_exit(signum))
            running.add(task)
            task.add_done_callback(running.discard)

        loop.call_soon_threadsafe(start)

    signal.signal(signal.SIGTERM, handler)

    def uninstall() -> None:
        if signal.getsignal(signal.SIGTERM) is handler:
            signal.signal(signal.SIGTERM, previous)

    return uninstall
