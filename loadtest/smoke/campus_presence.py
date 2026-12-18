"""F-RT v2 end-to-end smoke script: 2 DrainingServer instances, 50 campus clients, SIGTERM drain.

Run from the `backend/` directory (worktree Redis running):

    cd backend && uv run python ../loadtest/smoke/campus_presence.py

Safety:
- Refuses Redis DB 0 and isolates keys under `e2e:<run_tag>:` via REDIS_KEY_PREFIX.
- Always terminates spawned processes and deletes only `e2e:<run_tag>:*` keys.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import os
import secrets
import signal
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from apps.common.redis import delete_by_prefix  # noqa: E402


def log(message: str) -> None:
    print(f"[campus-e2e {time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


class SimpleWebSocket:
    """Minimal RFC 6455 asyncio WebSocket client (zero extra dependencies)."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self.close_code: int | None = None
        self.close_reason: str = ""
        self.closed = False

    @classmethod
    async def connect(cls, url: str, *, origin: str, timeout: float = 10.0) -> SimpleWebSocket:
        parsed = urlsplit(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=timeout,
        )
        ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Origin: {origin}\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        writer.write(req.encode("ascii"))
        await writer.drain()

        status_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if b"101" not in status_line:
            writer.close()
            raise RuntimeError(f"WS handshake failed: {status_line!r}")
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=timeout)
            if line in (b"\r\n", b"\n", b""):
                break
        return cls(reader, writer)

    def _encode_frame(self, opcode: int, payload: bytes) -> bytes:
        mask_key = secrets.token_bytes(4)
        length = len(payload)
        header = bytearray([0x80 | opcode])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask_key)
        masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return bytes(header) + masked

    async def send_json(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._writer.write(self._encode_frame(0x1, raw))
        await self._writer.drain()

    async def recv_json(self, timeout: float = 15.0) -> dict[str, Any] | None:
        while True:
            try:
                hdr = await asyncio.wait_for(self._reader.readexactly(2), timeout=timeout)
            except (asyncio.IncompleteReadError, ConnectionError):
                self.closed = True
                return None
            opcode = hdr[0] & 0x0F
            masked = bool(hdr[1] & 0x80)
            length = hdr[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", await self._reader.readexactly(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", await self._reader.readexactly(8))[0]
            mask_key = await self._reader.readexactly(4) if masked else b""
            payload = bytearray(await self._reader.readexactly(length)) if length else bytearray()
            if masked:
                for i in range(length):
                    payload[i] ^= mask_key[i % 4]

            if opcode == 0x1:
                return json.loads(bytes(payload).decode("utf-8"))
            if opcode == 0x8:
                if len(payload) >= 2:
                    self.close_code = struct.unpack("!H", payload[:2])[0]
                    self.close_reason = bytes(payload[2:]).decode("utf-8", errors="replace")
                self.closed = True
                with contextlib.suppress(Exception):
                    self._writer.write(self._encode_frame(0x8, bytes(payload[:2])))
                    await self._writer.drain()
                return None
            if opcode == 0x9:
                self._writer.write(self._encode_frame(0xA, bytes(payload)))
                await self._writer.drain()

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                self._writer.write(self._encode_frame(0x8, struct.pack("!H", 1000)))
                await self._writer.drain()
        with contextlib.suppress(Exception):
            self._writer.close()


@dataclass
class ClientHandle:
    server_idx: int
    ws: SimpleWebSocket
    latest: dict[str, Any] = field(default_factory=dict)
    reader_task: asyncio.Task[None] | None = None

    async def start_reader(self) -> None:
        async def _loop() -> None:
            while True:
                msg = await self.ws.recv_json(timeout=30.0)
                if msg is None:
                    return
                if msg.get("type") == "presence":
                    self.latest = msg

        self.reader_task = asyncio.create_task(_loop())


def guard_redis_db() -> int:
    redis_url = str(settings.REDIS_URL)
    redis_db = int((urlsplit(redis_url).path.lstrip("/") or "0").split("/")[0])
    if redis_db == 0:
        raise RuntimeError("Refusing to run campus_presence E2E against Redis DB 0.")
    return redis_db


async def wait_health_200(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                r = await client.get(f"{url}/api/v1/health")
                if r.status_code == 200:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.2)
    raise RuntimeError(f"Server did not become healthy: {url}")


async def wait_condition(predicate: Any, timeout: float, label: str) -> float:
    t0 = time.monotonic()
    deadline = t0 + timeout
    while time.monotonic() < deadline:
        if predicate():
            return time.monotonic() - t0
        await asyncio.sleep(0.1)
    raise AssertionError(f"Timed out waiting for: {label}")


async def run(args: argparse.Namespace) -> int:
    redis_db = guard_redis_db()
    run_tag = secrets.token_hex(4)
    e2e_prefix = f"e2e:{run_tag}:"
    settings.REDIS_KEY_PREFIX = e2e_prefix

    base_port = int(os.environ.get("BACKEND_PORT", "8030"))
    port1 = base_port
    port2 = base_port + 6
    origin = settings.DOMAIN

    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
    env["REDIS_KEY_PREFIX"] = e2e_prefix
    env["RT_DRAIN_TIMEOUT_SEC"] = str(args.drain_timeout)

    procs: list[subprocess.Popen[Any]] = []
    clients: list[ClientHandle] = []
    started = time.monotonic()

    try:
        for port in (port1, port2):
            p = subprocess.Popen(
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
                stderr=subprocess.DEVNULL,
            )
            procs.append(p)

        await asyncio.gather(
            wait_health_200(f"http://127.0.0.1:{port1}"),
            wait_health_200(f"http://127.0.0.1:{port2}"),
        )
        log(f"2 DrainingServer instances ready on {port1} & {port2} (redis_db={redis_db})")

        # 1. Connect 50 clients split across server 1 & server 2
        total_clients = args.clients
        half = total_clients // 2
        ws_urls = [f"ws://127.0.0.1:{port1}/ws/campus/", f"ws://127.0.0.1:{port2}/ws/campus/"]

        async def _open_one(idx: int) -> ClientHandle:
            s_idx = 0 if idx < half else 1
            ws = await SimpleWebSocket.connect(ws_urls[s_idx], origin=origin)
            first = await ws.recv_json(timeout=10.0)
            assert first is not None and first["type"] == "presence"
            handle = ClientHandle(server_idx=s_idx, ws=ws, latest=first)
            await handle.start_reader()
            return handle

        clients = list(await asyncio.gather(*(_open_one(i) for i in range(total_clients))))
        srv1_clients = [c for c in clients if c.server_idx == 0]
        srv2_clients = [c for c in clients if c.server_idx == 1]

        t_join = await wait_condition(
            lambda: (
                all(c.latest.get("total") == total_clients for c in srv1_clients)
                and all(c.latest.get("total") == total_clients for c in srv2_clients)
            ),
            timeout=5.0,
            label=f"both servers report total={total_clients}",
        )
        log(f"all {total_clients} clients converged on both servers in {t_join:.2f}s")

        # 2. Move subset of clients -> verify reflected on both servers within 2s
        # 15 -> os, 10 -> network, 5 -> db (spread across both servers)
        move_plan = (
            [(clients[i], "os") for i in range(15)]
            + [(clients[15 + i], "network") for i in range(10)]
            + [(clients[25 + i], "db") for i in range(5)]
        )
        await asyncio.gather(
            *(c.ws.send_json({"type": "move", "building_slug": slug}) for c, slug in move_plan)
        )
        expected_counts = {"os": 15, "network": 10, "db": 5}
        move_elapsed = await wait_condition(
            lambda: (
                srv1_clients[0].latest.get("counts") == expected_counts
                and srv2_clients[0].latest.get("counts") == expected_counts
                and srv1_clients[0].latest.get("total") == total_clients
                and srv2_clients[0].latest.get("total") == total_clients
            ),
            timeout=2.5,
            label=(
                f"move counts reflected on both servers "
                f"(srv1={srv1_clients[0].latest}, srv2={srv2_clients[0].latest})"
            ),
        )
        log(f"move counts reflected on both servers in {move_elapsed:.2f}s")

        # 3. SIGTERM server 2 -> server 2 clients get 1012, server 1 drops to remaining count
        t_sigterm = time.monotonic()
        procs[1].send_signal(signal.SIGTERM)

        # Wait for all server 2 clients to receive close 1012
        await asyncio.gather(
            *(
                asyncio.wait_for(c.reader_task, timeout=args.drain_timeout + 3.0)
                for c in srv2_clients
                if c.reader_task is not None
            )
        )
        close_codes_srv2 = [c.ws.close_code for c in srv2_clients]
        assert all(code == 1012 for code in close_codes_srv2), (
            f"Expected all 1012 on server 2, got {set(close_codes_srv2)}"
        )

        # Wait for server 2 process exit
        srv2_exit = await asyncio.to_thread(procs[1].wait, args.drain_timeout + 4.0)
        assert srv2_exit == 0, f"server 2 exited with {srv2_exit}"

        # Wait for server 1's total to drop to len(srv1_clients)
        expected_remaining = len(srv1_clients)
        await wait_condition(
            lambda: all(c.latest.get("total") == expected_remaining for c in srv1_clients),
            timeout=5.0,
            label=f"server 1 total drops to {expected_remaining}",
        )
        drain_reflect_sec = round(time.monotonic() - t_sigterm, 2)

        summary = {
            "result": "PASS",
            "clients": total_clients,
            "server1_clients": len(srv1_clients),
            "server2_clients": len(srv2_clients),
            "move_counts": expected_counts,
            "move_reflect_sec": round(move_elapsed, 2),
            "server2_close_code": 1012,
            "server2_closed_count": len(close_codes_srv2),
            "server1_total_after_drain": srv1_clients[0].latest.get("total"),
            "drain_reflect_sec": drain_reflect_sec,
            "elapsed_sec": round(time.monotonic() - started, 1),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        for c in clients:
            if c.reader_task is not None and not c.reader_task.done():
                c.reader_task.cancel()
            await c.ws.close()
        for p in procs:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=3)
        delete_by_prefix(e2e_prefix)


def main() -> int:
    parser = argparse.ArgumentParser(description="Campus presence v2 E2E smoke test")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--drain-timeout", type=int, default=4)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
