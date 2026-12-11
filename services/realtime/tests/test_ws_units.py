"""Unit tests for the connection layer (no network)."""

import asyncio
import logging

import pytest
from starlette.websockets import WebSocket
from tests.conftest import ORIGIN, fast_config
from uvicorn.protocols.utils import ClientDisconnected

from app.logfilter import WebSocketConnectionLogFilter
from app.settings import RealtimeConfig, origin_of
from app.ws.codes import BAD_MESSAGE, MESSAGE_TOO_BIG, SLOW_CONSUMER
from app.ws.connection import Connection, TokenBucket
from app.ws.manager import ConnectionManager, origin_allowed
from app.ws.protocol import ProtocolError, encode_message, frame_text, parse_message
from app.ws.stats import RealtimeStats
from campus_common import Settings


def test_frame_text_limits() -> None:
    assert frame_text({"type": "websocket.receive", "text": "a" * 1024}, max_bytes=1024)
    with pytest.raises(ProtocolError) as too_big:
        frame_text({"type": "websocket.receive", "text": "a" * 1025}, max_bytes=1024)
    assert too_big.value.close == MESSAGE_TOO_BIG
    with pytest.raises(ProtocolError) as multibyte:  # 342 chars, 1026 bytes
        frame_text({"type": "websocket.receive", "text": "가" * 342}, max_bytes=1024)
    assert multibyte.value.close == MESSAGE_TOO_BIG
    with pytest.raises(ProtocolError) as binary:
        frame_text({"type": "websocket.receive", "bytes": b"{}"}, max_bytes=1024)
    assert binary.value.close == BAD_MESSAGE


def test_parse_message_allowlist() -> None:
    allowed = frozenset({"move", "ping"})
    assert parse_message('{"type":"ping","extra":1}', allowed) == {"type": "ping", "extra": 1}
    bad_frames = ('{"type":"answer"}', '{"type":1}', "{}", "[]", "nope", '{"type":"ping","x":NaN}')
    for bad in bad_frames:
        with pytest.raises(ProtocolError) as excinfo:
            parse_message(bad, allowed)
        assert excinfo.value.close == BAD_MESSAGE


def test_encode_message_is_flat_and_compact() -> None:
    text = encode_message("presence", counts={"os": 2}, total=3)
    assert text == '{"type":"presence","counts":{"os":2},"total":3}'


def test_token_bucket() -> None:
    bucket = TokenBucket(capacity=2, rate=1.0, now=0.0)
    assert [bucket.take(0.0) for _ in range(3)] == [True, True, False]
    assert bucket.take(1.0) is True  # one token refilled after a second
    assert bucket.take(1.0) is False


def test_origin_rules() -> None:
    assert origin_of("http://localhost:5223/") == "http://localhost:5223"
    assert origin_of("https://Campus.Example/path?q=1") == "https://campus.example"
    assert origin_of("null") is None
    assert origin_allowed("http://web.test", ORIGIN)
    assert not origin_allowed(None, ORIGIN)
    assert not origin_allowed("", ORIGIN)
    assert not origin_allowed("https://web.test", ORIGIN)


def test_config_from_settings() -> None:
    settings = Settings(
        _env_file=None, domain="https://campus.example/app", rt_max_connections_per_ip=7
    )
    config = RealtimeConfig.from_settings(settings)
    assert config.allowed_origin == "https://campus.example"
    assert config.max_connections_per_ip == 7
    assert config.idle_timeout_sec == 75.0
    assert config.max_message_bytes == 1024


def test_origin_default_ports_are_normalized() -> None:
    assert origin_of("https://campus.example:443") == "https://campus.example"
    assert origin_of("HTTP://Campus.Example:80/") == "http://campus.example"
    assert origin_of("http://campus.example:443") == "http://campus.example:443"
    assert origin_of("https://campus.example:8443") == "https://campus.example:8443"
    assert origin_of("https://[::1]:443") == "https://[::1]"
    assert origin_of("https://campus.example:99999") is None
    assert origin_of("https://:443") is None

    config = RealtimeConfig.from_settings(
        Settings(_env_file=None, domain="https://campus.example:443")
    )
    allowed = config.allowed_origin
    assert allowed == "https://campus.example"
    assert origin_allowed("https://campus.example", allowed)  # what a browser sends
    assert origin_allowed("https://campus.example:443", allowed)
    assert origin_allowed("HTTPS://CAMPUS.EXAMPLE", allowed)
    assert origin_of("http://localhost:80") == "http://localhost"
    assert origin_allowed("http://localhost", "http://localhost")


def test_origin_header_must_be_a_bare_origin() -> None:
    allowed = "https://campus.example"
    for header in (
        "https://campus.example/",
        "https://campus.example/evil?x=1",
        "https://campus.example?x=1",
        "https://campus.example?",
        "https://campus.example#frag",
        "https://user@campus.example",
        "https://user:pw@campus.example",
        "https://evil@campus.example",
        "https://campus.example\\",
        "https://campus.example:8443",
        "http://campus.example",
        "https://campus.example.evil.com",
        "campus.example",
        "https://",
        "https://campus.example:",
        "https://[::1",
        "https://[::1]:x",
        "https://campus.example]",
        "null",
    ):
        assert not origin_allowed(header, allowed), header
    for url in ("https://[::1", "https://[", "http://]"):
        assert origin_of(url) is None, url


def test_ws_connection_log_lines_are_dropped() -> None:
    log_filter = WebSocketConnectionLogFilter()

    def record(msg: str, *args: object) -> logging.LogRecord:
        return logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, msg, args, None)

    assert not log_filter.filter(record('%s - "WebSocket %s" [accepted]', "203.0.113.9:5000", "/x"))
    assert not log_filter.filter(record('%s - "WebSocket %s" %d', "203.0.113.9:5000", "/x", 403))
    assert not log_filter.filter(record("connection open"))
    assert not log_filter.filter(record("connection closed"))
    assert not log_filter.filter(record("connection rejected (%d %s)", 403, "Forbidden"))
    assert not log_filter.filter(record("connection rejected (%d %s)", 503, "Unavailable"))
    assert log_filter.filter(record("Started server process [%d]", 1))


class _StuckSocket:
    """A peer that never reads: every send blocks."""

    async def send_text(self, text: str) -> None:
        await asyncio.Event().wait()


async def test_stuck_send_marks_slow_consumer() -> None:
    stats = RealtimeStats()
    conn = Connection(
        _StuckSocket(),  # type: ignore[arg-type]
        conn_id=1,
        route="campus",
        ip="203.0.113.9",
        config=fast_config(send_timeout_sec=0.05),
        stats=stats,
    )
    conn.start()
    assert conn.send("one")
    await asyncio.sleep(0.2)
    assert conn.close_request == SLOW_CONSUMER
    assert not conn.send("after close")
    await conn.finish()


async def test_full_send_queue_marks_slow_consumer() -> None:
    stats = RealtimeStats()
    conn = Connection(
        _StuckSocket(),  # type: ignore[arg-type]
        conn_id=1,
        route="campus",
        ip="203.0.113.9",
        config=fast_config(send_queue_size=2, send_timeout_sec=60),
        stats=stats,
    )
    conn.start()
    results = [conn.send(f"m{i}") for i in range(5)]
    await asyncio.sleep(0)
    assert results[:2] == [True, True]
    assert False in results
    assert conn.close_request == SLOW_CONSUMER
    assert stats.send_overflow == 1
    await conn.finish()


@pytest.mark.parametrize("error", [ClientDisconnected(), ConnectionResetError(), OSError()])
async def test_client_leaving_during_accept_is_quiet(error: OSError) -> None:
    """Before `accept` completes Starlette passes uvicorn's ClientDisconnected (an OSError)
    through instead of WebSocketDisconnect: no exception, nothing registered or counted."""
    stats = RealtimeStats()
    manager = ConnectionManager(fast_config(), stats)
    scope = {
        "type": "websocket",
        "path": "/rt/v1/campus",
        "headers": [(b"origin", ORIGIN.encode())],
        "client": ("203.0.113.9", 5000),
        "query_string": b"",
        "scheme": "ws",
        "server": ("test", 80),
        "subprotocols": [],
    }

    async def receive() -> dict[str, str]:
        return {"type": "websocket.connect"}

    async def send(message: dict[str, object]) -> None:
        if message["type"] == "websocket.accept":
            raise error

    assert await manager.open(WebSocket(scope, receive, send), "campus") is None
    assert manager.count() == 0
    assert dict(manager._per_ip) == {}
    assert stats.accepted == {} and stats.rejected == {} and stats.closed == {}
