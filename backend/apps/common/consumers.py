from __future__ import annotations

import time

from channels.generic.websocket import AsyncJsonWebsocketConsumer


class HealthConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket health consumer that sends hello with server_ts and closes with 1000."""

    async def connect(self) -> None:
        await self.accept()
        await self.send_json(
            {
                "type": "hello",
                "server_ts": int(time.time() * 1000),
            }
        )
        await self.close(code=1000)
