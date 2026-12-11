"""Public Campus Presence WebSocket consumer `/ws/campus/` (D42, D53, D60 — A ownership)."""

from __future__ import annotations

from typing import Any

from apps.campus.presence import campus_presence, is_valid_slug
from apps.common.ws.base import GuardedWebsocketConsumer
from apps.common.ws.codes import CLOSE_BAD_MESSAGE
from apps.common.ws.protocol import IDLE_TIMEOUT_SEC as _DEFAULT_IDLE_TIMEOUT_SEC
from apps.common.ws.protocol import WsProtocolError

CAMPUS_INBOUND_TYPES = frozenset({"move", "ping"})
IDLE_TIMEOUT_SEC = _DEFAULT_IDLE_TIMEOUT_SEC


class CampusPresenceConsumer(GuardedWebsocketConsumer):
    """Public campus presence consumer: C->S `move` / `ping`, S->C `presence` every 1s."""

    channel_layer_alias = None
    allowed_inbound_types = CAMPUS_INBOUND_TYPES

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.building: str | None = None
        self._presence_registered: bool = False

    def _get_idle_timeout_sec(self) -> float:
        return float(IDLE_TIMEOUT_SEC)

    async def on_connect(self) -> bool:
        self.building = None
        await campus_presence.register(self)
        self._presence_registered = True
        await self.send_encoded(campus_presence.initial_message())
        return True

    async def handle_message(self, payload: dict[str, Any]) -> None:
        msg_type = payload["type"]
        if msg_type == "ping":
            # Keepalive only (refreshes idle timer in base consumer, no server reply per 04-api §3).
            return

        # msg_type == "move"
        if "building_slug" not in payload:
            raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message")
        slug = payload["building_slug"]
        if slug is not None and not is_valid_slug(slug):
            raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message")
        # Store well-formed slug (or None); unknown/unloaded slugs resolve to None at aggregation.
        self.building = slug

    async def on_cleanup(self) -> None:
        if self._presence_registered:
            self._presence_registered = False
            await campus_presence.unregister(self)
