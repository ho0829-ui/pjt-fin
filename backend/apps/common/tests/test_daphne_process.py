"""Real-subprocess integration tests for config.daphne_server draining (503/1012) and 4503."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import secrets
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from django.conf import settings

from apps.campus.presence import presence_instances_key
from apps.common.redis import delete_by_prefix, get_redis
from apps.goldenbell import redis_lua as gb

BACKEND_DIR = Path(__file__).resolve().parents[3]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _ws_handshake(
    port: int,
    path: str,
    origin: str,
    *,
    rcvbuf: int | None = None,
    timeout: float = 5.0,
) -> tuple[int, asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection("127.0.0.1", port),
        timeout=timeout,
    )
    if rcvbuf is not None:
        raw_sock = writer.get_extra_info("socket")
        if raw_sock is not None:
            raw_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
    ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Origin: {origin}\r\n"
        f"Sec-WebSocket-Key: {ws_key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    )
    writer.write(req.encode("ascii"))
    await writer.drain()
    status_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
    parts = status_line.decode("latin1").split()
    status_code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    while True:
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if line in (b"\r\n", b"\n", b""):
            break
    return status_code, reader, writer


async def _read_until_close(
    reader: asyncio.StreamReader,
    *,
    timeout: float = 8.0,
) -> tuple[int | None, str]:
    """Read RFC 6455 frames until a Close frame arrives; return (code, reason)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rem = max(0.05, deadline - time.monotonic())
        try:
            hdr = await asyncio.wait_for(reader.readexactly(2), timeout=rem)
        except (asyncio.IncompleteReadError, ConnectionError):
            return None, ""
        opcode = hdr[0] & 0x0F
        masked = bool(hdr[1] & 0x80)
        length = hdr[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", await reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await reader.readexactly(8))[0]
        mask_key = await reader.readexactly(4) if masked else b""
        payload = bytearray(await reader.readexactly(length)) if length else bytearray()
        if masked:
            for i in range(length):
                payload[i] ^= mask_key[i % 4]
        if opcode == 0x8:
            if len(payload) >= 2:
                code = struct.unpack("!H", payload[:2])[0]
                reason = bytes(payload[2:]).decode("utf-8", errors="replace")
                return code, reason
            return 1005, ""
    return None, ""


async def _wait_http_200(url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                resp = await client.get(url)
                if resp.status_code == 200:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {url}")


@pytest.mark.asyncio
async def test_daphne_server_sigterm_draining_503_1012_and_redis_cleanup() -> None:
    port = _free_port()
    tag = secrets.token_hex(4)
    proc_prefix = f"test:{settings.WORKTREE_SLOT}:drain-{tag}:"
    prev_prefix = settings.REDIS_KEY_PREFIX

    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
    env["REDIS_KEY_PREFIX"] = proc_prefix
    env["RT_DRAIN_TIMEOUT_SEC"] = "4"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "config.daphne_server",
            "--access-log",
            "/dev/null",
            "-b",
            "127.0.0.1",
            "-p",
            str(port),
            "config.asgi:application",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    writers: list[asyncio.StreamWriter] = []
    try:
        await _wait_http_200(f"http://127.0.0.1:{port}/api/v1/health")

        # Seed a live Golden Bell event & ticket in Redis under proc_prefix
        settings.REDIS_KEY_PREFIX = proc_prefix
        event_id = 99001
        r = get_redis()
        scripts = gb.GbScripts.register(r)
        k = gb.GbKeys(event_id)
        scripts.start(
            keys=[k.state, k.answer_key, k.alive, k.board, k.nick, k.eliminated, k.instances],
            args=["1", "10000", "500", "1700000000000", "1", "0"],
        )
        gb_ticket = secrets.token_urlsafe(16)
        scripts.join(
            keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(gb_ticket)],
            args=[
                "101",
                "drain-tester",
                gb.GbTicket(event_id=event_id, participant_id=101, role=gb.Role.PLAYER).encode(),
                "60",
            ],
        )

        # Connect 3 campus clients + 1 goldenbell client
        origin = settings.DOMAIN
        clients: list[tuple[str, asyncio.StreamReader, asyncio.StreamWriter]] = []
        for idx in range(3):
            code, rdr, wr = await _ws_handshake(port, "/ws/campus/", origin)
            assert code == 101
            writers.append(wr)
            clients.append((f"campus-{idx}", rdr, wr))

        gb_code, gb_rdr, gb_wr = await _ws_handshake(
            port, f"/ws/golden-bell/{event_id}/?ticket={gb_ticket}", origin
        )
        assert gb_code == 101
        writers.append(gb_wr)
        clients.append(("goldenbell", gb_rdr, gb_wr))

        # Wait past 1s tick so both presence:inst:* and gb:99001:stats:* are written
        await asyncio.sleep(1.3)
        assert r.zcard(presence_instances_key()) == 1
        assert r.zcard(k.instances) == 1

        # Send SIGTERM -> server starts draining
        close_tasks = [asyncio.create_task(_read_until_close(rdr)) for _lbl, rdr, _wr in clients]
        proc.send_signal(signal.SIGTERM)

        # Wait briefly for draining flag to flip, then verify HTTP 503 on health & new WS handshake
        await asyncio.sleep(0.25)
        async with httpx.AsyncClient(timeout=2.0) as http:
            r_health = await http.get(f"http://127.0.0.1:{port}/api/v1/health")
            assert r_health.status_code == 503
            assert r_health.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

            r_ready = await http.get(f"http://127.0.0.1:{port}/api/v1/health/ready")
            assert r_ready.status_code == 503
            assert r_ready.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

        deny_status, _dr, dw = await _ws_handshake(port, "/ws/campus/", origin)
        dw.close()
        assert deny_status == 503

        # All 4 existing connections (campus + goldenbell) receive 1012 server_restart
        close_results = await asyncio.gather(*close_tasks)
        for (lbl, _rdr, _wr), (close_code, close_reason) in zip(
            clients, close_results, strict=True
        ):
            assert close_code == 1012, f"{lbl} got close_code={close_code}"
            assert close_reason == "server_restart", f"{lbl} got reason={close_reason!r}"

        # Close client sockets so server finishes promptly inside RT_DRAIN_TIMEOUT_SEC
        for wr in writers:
            wr.close()
        writers.clear()

        exit_code = await asyncio.to_thread(proc.wait, 8.0)
        assert exit_code == 0

        # Redis instance keys cleaned up during drain
        assert r.zcard(presence_instances_key()) == 0
        assert list(r.scan_iter(match=f"{proc_prefix}presence:inst:*")) == []
        assert r.zcard(k.instances) == 0
        assert list(r.scan_iter(match=f"{proc_prefix}gb:{event_id}:stats:*")) == []
    finally:
        for wr in writers:
            with contextlib.suppress(Exception):
                wr.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        if proc.stderr is not None:
            proc.stderr.close()
        settings.REDIS_KEY_PREFIX = prev_prefix
        delete_by_prefix(proc_prefix)


@pytest.mark.asyncio
async def test_daphne_server_slow_consumer_4503_disconnects_and_releases_ip_slot() -> None:
    port = _free_port()
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
    env["RT_SEND_BUFFER_LIMIT_BYTES"] = "4096"
    env["TEST_SLOW_CONSUMER_WINDOW_SEC"] = "1.0"
    env["TEST_SLOW_CONSUMER_ABORT_GRACE_SEC"] = "0.2"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "config.daphne_server",
            "--access-log",
            "/dev/null",
            "-b",
            "127.0.0.1",
            "-p",
            str(port),
            "apps.common.tests.slow_consumer_asgi:application",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    raw_sock: socket.socket | None = None
    try:
        await _wait_http_200(f"http://127.0.0.1:{port}/ip-count")

        # Raw TCP socket with tiny SO_RCVBUF set BEFORE connect() and never read after handshake,
        # so the peer TCP window stays full and Twisted's send buffer exceeds bufferSize.
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        raw_sock.settimeout(5.0)
        await asyncio.to_thread(raw_sock.connect, ("127.0.0.1", port))
        ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        req = (
            f"GET /ws/flood/ HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Origin: {settings.DOMAIN}\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        await asyncio.to_thread(raw_sock.sendall, req.encode("ascii"))

        def _read_handshake_headers() -> bytes:
            assert raw_sock is not None
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = raw_sock.recv(1)
                if not chunk:
                    break
                buf += chunk
            return buf

        hdrs = await asyncio.to_thread(_read_handshake_headers)
        assert b"101" in hdrs.splitlines()[0]

        async with httpx.AsyncClient(timeout=2.0) as http:
            r1 = await http.get(f"http://127.0.0.1:{port}/ip-count")
            assert r1.status_code == 200
            data1 = r1.json()
            assert data1["active"] == 1
            assert sum(data1["ip_counts"].values()) == 1

            # Poll until SlowConsumerProducer detects >= 1s sustained congestion and drops conn
            deadline = time.monotonic() + 8.0
            final_data: dict[str, Any] = data1
            while time.monotonic() < deadline:
                resp = await http.get(f"http://127.0.0.1:{port}/ip-count")
                final_data = resp.json()
                if final_data["active"] == 0 and final_data["ip_counts"] == {}:
                    break
                await asyncio.sleep(0.2)

            assert final_data["active"] == 0
            assert final_data["ip_counts"] == {}
    finally:
        if raw_sock is not None:
            with contextlib.suppress(Exception):
                raw_sock.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        if proc.stderr is not None:
            proc.stderr.close()


def _encode_client_text_frame(text: str) -> bytes:
    payload = text.encode("utf-8")
    mask = secrets.token_bytes(4)
    header = bytearray([0x81])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(header) + masked


@pytest.mark.asyncio
async def test_plain_daphne_oversized_frame_closes_1000_releases_slot_and_unmatched_ws_403() -> (
    None
):
    """L3 & Nit 6: Plain daphne falls back 1009->1000 cleanly; unknown WS -> HTTP 403."""
    port = _free_port()
    tag = secrets.token_hex(4)
    proc_prefix = f"test:{settings.WORKTREE_SLOT}:plain-{tag}:"
    prev_prefix = settings.REDIS_KEY_PREFIX

    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
    env["REDIS_KEY_PREFIX"] = proc_prefix
    env["RT_MAX_CONNECTIONS_PER_IP"] = "2"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "daphne",
            "--access-log",
            "/dev/null",
            "-b",
            "127.0.0.1",
            "-p",
            str(port),
            "config.asgi:application",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    writers: list[asyncio.StreamWriter] = []
    try:
        await _wait_http_200(f"http://127.0.0.1:{port}/api/v1/health")
        origin = settings.DOMAIN

        # Nit 6: Unmatched WS route rejected with HTTP 403 before accept (not 500)
        unmatched_status, _ur, uw = await _ws_handshake(port, "/ws/golden-bell/abc/", origin)
        uw.close()
        assert unmatched_status == 403

        # L3: Oversized 1025+ byte frame on plain daphne closes with 1000 (no zombie slot)
        st1, r1, w1 = await _ws_handshake(port, "/ws/campus/", origin)
        assert st1 == 101
        writers.append(w1)
        w1.write(_encode_client_text_frame('{"type":"ping","pad":"' + ("x" * 1050) + '"}'))
        await w1.drain()
        code1, _reason1 = await _read_until_close(r1, timeout=5.0)
        assert code1 == 1000
        w1.close()
        writers.remove(w1)
        await asyncio.sleep(0.2)

        # Both IP slots (cap=2) are free: 2 fresh connections succeed, 3rd gets 4429
        live: list[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = []
        for _ in range(2):
            st, rdr, wr = await _ws_handshake(port, "/ws/campus/", origin)
            assert st == 101
            writers.append(wr)
            live.append((rdr, wr))

        st3, r3, w3 = await _ws_handshake(port, "/ws/campus/", origin)
        assert st3 == 101
        writers.append(w3)
        code3, _reason3 = await _read_until_close(r3, timeout=5.0)
        assert code3 == 4429

        # First two connections are still open (neither received a close frame)
        for rdr, _wr in live:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(_read_until_close(rdr, timeout=0.4), timeout=0.35)
    finally:
        for wr in writers:
            with contextlib.suppress(Exception):
                wr.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        if proc.stderr is not None:
            proc.stderr.close()
        settings.REDIS_KEY_PREFIX = prev_prefix
        delete_by_prefix(proc_prefix)
