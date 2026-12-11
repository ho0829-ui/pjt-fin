from __future__ import annotations

import pytest
from channels.testing import WebsocketCommunicator

from config.asgi import application


@pytest.mark.asyncio
async def test_ws_health_sends_hello_and_closes_1000() -> None:
    communicator = WebsocketCommunicator(
        application,
        "/ws/health/",
        headers=[(b"origin", b"http://localhost:5203")],
    )
    connected, _ = await communicator.connect()
    assert connected is True

    message = await communicator.receive_json_from()
    assert message["type"] == "hello"
    assert isinstance(message["server_ts"], int)
    assert message["server_ts"] > 0

    close_event = await communicator.receive_output()
    assert close_event["type"] == "websocket.close"
    assert close_event["code"] == 1000

    await communicator.disconnect()


@pytest.mark.asyncio
async def test_ws_health_rejects_disallowed_origin() -> None:
    communicator = WebsocketCommunicator(
        application,
        "/ws/health/",
        headers=[(b"origin", b"https://evil.example.com")],
    )
    connected, _ = await communicator.connect()
    assert connected is False
    await communicator.disconnect()
