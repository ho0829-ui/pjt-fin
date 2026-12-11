from __future__ import annotations

import pytest
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import override_settings

from config.asgi import application


@pytest.mark.asyncio
async def test_ws_health_sends_hello_and_closes_1000() -> None:
    communicator = WebsocketCommunicator(
        application,
        "/ws/health/",
        headers=[(b"origin", settings.DOMAIN.encode("ascii"))],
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
@pytest.mark.parametrize(
    "bad_origin",
    [
        b"https://evil.example.com",
        b"http://localhost:9999",  # same host, wrong port
        b"https://localhost:5203",  # same host+port, wrong scheme
        b"http://127.0.0.1:5203",  # different host
    ],
)
async def test_ws_health_rejects_disallowed_origins(bad_origin: bytes) -> None:
    with override_settings(CORS_ALLOWED_ORIGINS=["http://localhost:5203"]):
        communicator = WebsocketCommunicator(
            application,
            "/ws/health/",
            headers=[(b"origin", bad_origin)],
        )
        connected, _ = await communicator.connect()
        assert connected is False
        await communicator.disconnect()


@pytest.mark.asyncio
async def test_ws_origin_matches_domain_not_allowed_hosts_in_prod_like_setup() -> None:
    with override_settings(
        ALLOWED_HOSTS=["api.campus.example"],
        CORS_ALLOWED_ORIGINS=["https://campus.example"],
    ):
        web_comm = WebsocketCommunicator(
            application,
            "/ws/health/",
            headers=[(b"origin", b"https://campus.example")],
        )
        connected, _ = await web_comm.connect()
        assert connected is True
        await web_comm.disconnect()

        api_host_comm = WebsocketCommunicator(
            application,
            "/ws/health/",
            headers=[(b"origin", b"https://api.campus.example")],
        )
        connected_api, _ = await api_host_comm.connect()
        assert connected_api is False
        await api_host_comm.disconnect()
