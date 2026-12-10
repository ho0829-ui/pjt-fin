"""``/rt/v1/golden-bell/{event_id}?ticket=<ws_ticket>`` — Core `join` ticket only, Origin-checked.

C→S ``answer``, ``ping``; S→C ``state``, ``question``, ``ack``, ``rejected``, ``reveal``,
``eliminated``, ``board``, ``ended``, ``host_stats``, ``pong`` (04-api.md §3).
"""

import logging

from fastapi import APIRouter, WebSocket
from redis.exceptions import RedisError

from app.golden_bell import messages as m
from app.golden_bell.hub import GoldenBellHub
from app.ws.codes import INTERNAL_ERROR
from app.ws.manager import ConnectionManager

logger = logging.getLogger(__name__)


def build_golden_bell_router(manager: ConnectionManager, hub: GoldenBellHub) -> APIRouter:
    router = APIRouter()

    @router.websocket(m.PATH)
    async def golden_bell(websocket: WebSocket, event_id: str) -> None:
        conn = await manager.open(websocket, m.ROUTE)
        if conn is None:
            return
        try:
            try:
                await hub.admit(conn, event_id, websocket.query_params.get("ticket"))
            except (RedisError, OSError) as exc:
                logger.warning("golden bell admission failed (%s)", type(exc).__name__)
                conn.request_close(INTERNAL_ERROR)
            except Exception:
                logger.exception("golden bell admission failed")
                conn.request_close(INTERNAL_ERROR)
            await manager.serve(conn, m.TYPES, hub.on_message)
        finally:
            hub.remove(conn)

    return router
