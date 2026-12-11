"""Process-wide realtime runtime: instance ID, shared IP limits, registry, and SIGTERM draining."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import secrets
import socket
import time
from collections.abc import Awaitable, Callable
from typing import Any

from django.conf import settings

from apps.common.ws import state as draining_state
from apps.common.ws.codes import CLOSE_SERVER_RESTART, SERVER_RESTART

logger = logging.getLogger(__name__)

_DRAIN_BATCHES = 10
DrainHook = Callable[[], Awaitable[None]]


def new_instance_id() -> str:
    """Process-unique ASGI server instance ID: ``{hostname}-{pid}-{8hex}`` (D34, D60)."""
    return f"{socket.gethostname()}-{os.getpid()}-{secrets.token_hex(4)}"


class RealtimeRuntime:
    """Single source of truth per ASGI process for WS connections, IP caps, and draining."""

    def __init__(
        self,
        instance_id: str | None = None,
        *,
        shared_draining: bool = False,
    ) -> None:
        self.instance_id: str = instance_id or new_instance_id()
        self._shared_draining: bool = shared_draining
        self._draining: bool = False
        self._ip_counts: dict[str, int] = {}
        self._connections: set[Any] = set()
        self._drain_hooks: list[DrainHook] = []
        self._empty_waiters: list[asyncio.Event] = []

    # --- Draining flag (read by health endpoints, Daphne onConnect, and consumers) ---------

    def is_draining(self) -> bool:
        if self._shared_draining:
            return draining_state.is_draining()
        return self._draining

    def set_draining(self, value: bool) -> None:
        if self._shared_draining:
            draining_state.set_draining(value)
        else:
            self._draining = bool(value)

    # --- Process-wide per-IP connection cap (campus + goldenbell combined, D60) ------------

    def try_acquire_ip_slot(self, client_ip: str) -> bool:
        limit = int(getattr(settings, "RT_MAX_CONNECTIONS_PER_IP", 200))
        if limit <= 0:
            self._ip_counts[client_ip] = self._ip_counts.get(client_ip, 0) + 1
            return True
        current = self._ip_counts.get(client_ip, 0)
        if current >= limit:
            return False
        self._ip_counts[client_ip] = current + 1
        return True

    def release_ip_slot(self, client_ip: str) -> None:
        current = self._ip_counts.get(client_ip, 0)
        if current <= 1:
            self._ip_counts.pop(client_ip, None)
        else:
            self._ip_counts[client_ip] = current - 1

    def ip_count(self, client_ip: str) -> int:
        return self._ip_counts.get(client_ip, 0)

    # --- Active connection registry --------------------------------------------------------

    def register_connection(self, consumer: Any) -> None:
        self._connections.add(consumer)

    def unregister_connection(self, consumer: Any) -> None:
        self._connections.discard(consumer)
        if not self._connections:
            for waiter in list(self._empty_waiters):
                waiter.set()

    def active_count(self) -> int:
        return len(self._connections)

    def connections(self) -> list[Any]:
        return list(self._connections)

    # --- Drain hooks (Redis instance key cleanup on shutdown) ------------------------------

    def register_drain_hook(self, hook: DrainHook) -> None:
        if hook not in self._drain_hooks:
            self._drain_hooks.append(hook)

    def unregister_drain_hook(self, hook: DrainHook) -> None:
        with contextlib.suppress(ValueError):
            self._drain_hooks.remove(hook)

    async def _run_drain_hooks(self, timeout_sec: float) -> None:
        if not self._drain_hooks:
            return
        per_hook = max(0.5, timeout_sec)
        for hook in list(self._drain_hooks):
            try:
                await asyncio.wait_for(hook(), timeout=per_hook)
            except Exception as exc:
                logger.warning(
                    "realtime drain cleanup hook failed (%s)",
                    type(exc).__name__,
                )

    async def drain(
        self,
        *,
        timeout_sec: float | None = None,
        code: int = CLOSE_SERVER_RESTART,
        reason: str = SERVER_RESTART.reason,
    ) -> int:
        """Flag draining, stagger-close all WS connections over first half, clean Redis keys.

        Returns the number of connections still registered when the timeout expires.
        """
        self.set_draining(True)
        total_timeout = (
            float(timeout_sec)
            if timeout_sec is not None
            else float(getattr(settings, "RT_DRAIN_TIMEOUT_SEC", 10))
        )
        deadline = time.monotonic() + max(0.0, total_timeout)

        # Stagger-close active connections first, then clean Redis instance keys once all
        # connections have closed (or when the drain timeout expires).
        conns = self.connections()
        logger.warning(
            "realtime draining started: instance=%s connections=%d timeout=%.2fs",
            self.instance_id,
            len(conns),
            total_timeout,
        )

        waiter = asyncio.Event()
        if not self._connections:
            waiter.set()
        self._empty_waiters.append(waiter)

        try:
            if conns:
                spread_sec = max(0.0, total_timeout / 2.0)
                batches = max(1, min(_DRAIN_BATCHES, len(conns)))
                step = spread_sec / batches if batches > 1 else 0.0
                for idx in range(batches):
                    batch = conns[idx::batches]
                    close_tasks = [self._close_one(conn, code, reason) for conn in batch]
                    if close_tasks:
                        await asyncio.gather(*close_tasks, return_exceptions=True)
                    if idx < batches - 1 and step > 0:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        await asyncio.sleep(min(step, remaining))

            remaining = deadline - time.monotonic()
            if not waiter.is_set() and remaining > 0:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(waiter.wait(), timeout=remaining)

            hook_budget = max(0.5, min(2.0, max(0.0, deadline - time.monotonic())))
            await self._run_drain_hooks(hook_budget)
        finally:
            with contextlib.suppress(ValueError):
                self._empty_waiters.remove(waiter)

        left = self.active_count()
        logger.info(
            "realtime draining finished: instance=%s remaining=%d",
            self.instance_id,
            left,
        )
        return left

    @staticmethod
    async def _close_one(conn: Any, code: int, reason: str) -> None:
        closer = getattr(conn, "close_for_drain", None)
        if callable(closer):
            await closer(code=code, reason=reason)
        else:
            await conn.close(code=code)

    def reset_for_tests(self) -> None:
        """Reset transient runtime state between tests (keeps registered drain hooks)."""
        self.set_draining(False)
        self._ip_counts.clear()
        self._connections.clear()
        self._empty_waiters.clear()


ws_runtime = RealtimeRuntime(shared_draining=True)


def is_draining() -> bool:
    """Shared draining state accessor (used by health endpoints, Daphne, and WS consumers)."""
    return draining_state.is_draining()
