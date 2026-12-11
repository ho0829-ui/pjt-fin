"""Connections of this server: admission, the receive loop, broadcast, and draining.

The connection list (and per-IP counts derived from it) is the only in-memory state a
Realtime server keeps; shared numbers go to Redis every tick (services/realtime/CLAUDE.md).
"""

import asyncio
import itertools
import logging
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket
from starlette.responses import Response
from starlette.websockets import WebSocketDisconnect

from app.settings import RealtimeConfig, origin_of
from app.ws.codes import INTERNAL_ERROR, RATE_LIMITED, SERVER_RESTART, TOO_MANY_CONNECTIONS, Close
from app.ws.connection import Connection
from app.ws.protocol import ProtocolError, frame_text, parse_message
from app.ws.stats import RealtimeStats
from campus_common.client_ip import get_client_ip

logger = logging.getLogger(__name__)

MessageHandler = Callable[[Connection, dict[str, Any]], Awaitable[None]]

_DENIAL_EXTENSION = "websocket.http.response"
_DRAIN_BATCHES = 10


def origin_allowed(header: str | None, allowed_origin: str) -> bool:
    """Browsers always send ``Origin`` on a WebSocket handshake; missing or different -> deny.

    The header must be a bare origin (RFC 6454 ``scheme://host[:port]``): a path (even a
    trailing ``/``), query, fragment or userinfo is refused instead of being cut off.
    """
    if not header:
        return False
    value = header.strip()
    _scheme, sep, authority = value.partition("://")
    if not sep or not authority or authority.endswith(":"):  # empty port: not a bare origin
        return False
    if any(ch in authority for ch in "/?#@\\"):
        return False
    return origin_of(value) == allowed_origin


async def deny_handshake(ws: WebSocket, status_code: int) -> None:
    """Refuse before ``accept`` with a plain HTTP status (a browser only sees close 1006)."""
    if _DENIAL_EXTENSION in ws.scope.get("extensions", {}):
        await ws.send_denial_response(Response(status_code=status_code))
    else:  # servers without the extension answer a pre-accept close with HTTP 403
        await ws.close(code=1008)


class ConnectionManager:
    def __init__(self, config: RealtimeConfig, stats: RealtimeStats) -> None:
        self._config = config
        self._stats = stats
        self._ids = itertools.count(1)
        self._routes: defaultdict[str, set[Connection]] = defaultdict(set)
        self._per_ip: Counter[str] = Counter()
        self._empty = asyncio.Event()
        self._empty.set()
        self.draining = False

    # --- bookkeeping ----------------------------------------------------------------------
    def count(self, route: str | None = None) -> int:
        if route is not None:
            return len(self._routes.get(route, ()))
        return sum(len(conns) for conns in self._routes.values())

    def connections(self, route: str | None = None) -> list[Connection]:
        if route is not None:
            return list(self._routes.get(route, ()))
        return [conn for conns in self._routes.values() for conn in conns]

    def _register(self, conn: Connection) -> None:
        self._routes[conn.route].add(conn)
        self._per_ip[conn.ip] += 1
        self._empty.clear()

    def _unregister(self, conn: Connection) -> None:
        self._routes[conn.route].discard(conn)
        self._per_ip[conn.ip] -= 1
        if self._per_ip[conn.ip] <= 0:
            del self._per_ip[conn.ip]
        if self.count() == 0:
            self._empty.set()

    # --- admission ------------------------------------------------------------------------
    async def open(self, ws: WebSocket, route: str) -> Connection | None:
        """Admit one handshake: draining -> 503, Origin -> 403, per-IP cap -> close 4429."""
        if self.draining:
            self._stats.rejected["draining"] += 1
            await deny_handshake(ws, 503)
            return None
        if not origin_allowed(ws.headers.get("origin"), self._config.allowed_origin):
            self._stats.rejected["origin"] += 1
            await deny_handshake(ws, 403)
            return None
        try:
            await ws.accept()
        except (WebSocketDisconnect, OSError):
            # The client left during the handshake. Before `accept` Starlette does not turn
            # uvicorn's ClientDisconnected (an OSError) into WebSocketDisconnect.
            return None
        ip = get_client_ip(ws)
        cap = self._config.max_connections_per_ip
        if cap > 0 and self._per_ip[ip] >= cap:
            self._stats.rejected[TOO_MANY_CONNECTIONS.reason] += 1
            await self._close_unregistered(ws, TOO_MANY_CONNECTIONS)
            return None
        conn = Connection(
            ws,
            conn_id=next(self._ids),
            route=route,
            ip=ip,
            config=self._config,
            stats=self._stats,
        )
        self._register(conn)
        conn.start()
        self._stats.accepted[route] += 1
        if self.draining:  # drain started while this handshake was in flight
            conn.request_close(SERVER_RESTART)
        return conn

    async def _close_unregistered(self, ws: WebSocket, close: Close) -> None:
        try:
            async with asyncio.timeout(self._config.close_timeout_sec):
                await ws.close(close.code, close.reason)
        except Exception:
            logger.debug("close handshake did not finish (reason=%s)", close.reason)

    # --- receive loop ---------------------------------------------------------------------
    async def serve(
        self,
        conn: Connection,
        allowed_types: frozenset[str],
        on_message: MessageHandler,
    ) -> None:
        """Run the connection until it closes, then send the close frame and unregister."""
        try:
            while True:
                message = await conn.receive()
                if message is None:
                    break
                if message["type"] == "websocket.disconnect":
                    conn.mark_peer_closed()
                    break
                try:
                    text = frame_text(message, max_bytes=self._config.max_message_bytes)
                    if not conn.take_token():
                        conn.request_close(RATE_LIMITED)
                        break
                    data = parse_message(text, allowed_types)
                    conn.last_recv = conn.now()
                    self._stats.messages_in[data["type"]] += 1
                    await on_message(conn, data)
                except ProtocolError as exc:
                    conn.request_close(exc.close)
                    break
                if conn.closing:
                    break
        except Exception:
            logger.exception("websocket handler failed (route=%s)", conn.route)
            conn.request_close(INTERNAL_ERROR)
        finally:
            try:
                await conn.finish()
            finally:
                self._unregister(conn)
                reason = "peer" if conn.close_request is None else conn.close_request.reason
                self._stats.closed[reason] += 1
                logger.debug("websocket closed (route=%s, reason=%s)", conn.route, reason)

    # --- fan-out --------------------------------------------------------------------------
    def broadcast(self, route: str, text: str) -> int:
        """Queue the same text on every connection of ``route``; returns how many took it."""
        sent = 0
        for conn in self.connections(route):
            if conn.send(text):
                sent += 1
        return sent

    # --- shutdown -------------------------------------------------------------------------
    async def drain(self, close: Close = SERVER_RESTART) -> int:
        """Refuse new handshakes, close every connection spread over the drain window, and wait.

        Returns the number of connections still open when the wait ran out.
        """
        self.draining = True
        conns = self.connections()
        logger.info("draining: closing %d connections", len(conns))
        batches = max(1, min(_DRAIN_BATCHES, len(conns)))
        step = self._config.drain_spread_sec / batches
        for index in range(batches):
            for conn in conns[index::batches]:
                conn.request_close(close)
            if index < batches - 1:
                await asyncio.sleep(step)
        try:
            async with asyncio.timeout(self._config.drain_timeout_sec):
                await self._empty.wait()
        except TimeoutError:
            pass
        left = self.count()
        logger.info("drain finished: %d connections left", left)
        return left
