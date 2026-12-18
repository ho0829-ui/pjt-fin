"""Test-only ASGI app for real-process slow-consumer 4503 verification (never used in prod)."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import django
from channels.routing import ProtocolTypeRouter, URLRouter
from django.conf import settings
from django.urls import path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django.setup()

# Keep the real-process slow consumer test fast while exercising the Twisted IPushProducer path
settings.RT_SLOW_CONSUMER_WINDOW_SEC = float(os.environ.get("TEST_SLOW_CONSUMER_WINDOW_SEC", "1.0"))
settings.RT_SLOW_CONSUMER_ABORT_GRACE_SEC = float(
    os.environ.get("TEST_SLOW_CONSUMER_ABORT_GRACE_SEC", "0.3")
)

from apps.common.ws.base import GuardedWebsocketConsumer  # noqa: E402
from apps.common.ws.runtime import ws_runtime  # noqa: E402


class FloodConsumer(GuardedWebsocketConsumer):
    """Test-only consumer that blasts 4KiB text frames continuously to fill TCP send buffers."""

    allowed_inbound_types = frozenset({"ping"})

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._flood_task: asyncio.Task[None] | None = None

    async def on_connect(self) -> bool:
        self._flood_task = asyncio.create_task(self._flood())
        return True

    async def _flood(self) -> None:
        chunk = json.dumps({"type": "flood", "data": "x" * 4000})
        try:
            while not self.closed:
                await self.send_encoded(chunk)
                await asyncio.sleep(0.002)
        except asyncio.CancelledError:
            return
        except Exception:
            return

    async def on_cleanup(self) -> None:
        if self._flood_task is not None and not self._flood_task.done():
            self._flood_task.cancel()
            self._flood_task = None


async def _http_probe(scope: dict[str, Any], receive: Any, send: Any) -> None:
    body = json.dumps(
        {
            "active": ws_runtime.active_count(),
            "ip_counts": dict(ws_runtime._ip_counts),
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


application = ProtocolTypeRouter(
    {
        "http": _http_probe,
        "websocket": URLRouter(
            [
                path("ws/flood/", FloodConsumer.as_asgi()),
            ]
        ),
    }
)
