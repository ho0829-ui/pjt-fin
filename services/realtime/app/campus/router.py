"""``wss://<domain>/rt/v1/campus`` — public (no ticket), Origin-checked (04-api.md §3).

C→S ``move {building_slug | null}`` and ``ping``; S→C ``presence {counts, total}`` every tick.
"""

from typing import Any

from fastapi import APIRouter, WebSocket

from app.campus.buildings import BuildingSlugs, is_valid_slug
from app.campus.presence import ROUTE, CampusPresence
from app.ws.codes import BAD_MESSAGE
from app.ws.connection import Connection
from app.ws.manager import ConnectionManager
from app.ws.protocol import ProtocolError

CAMPUS_PATH = "/rt/v1/campus"
CAMPUS_TYPES = frozenset({"move", "ping"})


def build_campus_router(
    manager: ConnectionManager,
    presence: CampusPresence,
    slugs: BuildingSlugs,
) -> APIRouter:
    router = APIRouter()

    async def on_message(conn: Connection, data: dict[str, Any]) -> None:
        if data["type"] == "ping":  # only refreshes the idle deadline (no reply)
            return
        if "building_slug" not in data:
            raise ProtocolError(BAD_MESSAGE, "move without building_slug")
        slug = data["building_slug"]
        if slug is not None and not is_valid_slug(slug):
            raise ProtocolError(BAD_MESSAGE, "malformed building_slug")
        # counted at the next tick; an unknown slug counts as outside
        conn.state["building"] = slugs.resolve(slug)

    @router.websocket(CAMPUS_PATH)
    async def campus(websocket: WebSocket) -> None:
        conn = await manager.open(websocket, ROUTE)
        if conn is None:
            return
        conn.state["building"] = None
        if presence.snapshot is not None:
            conn.send(presence.snapshot)
        await manager.serve(conn, CAMPUS_TYPES, on_message)

    return router
