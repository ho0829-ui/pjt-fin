"""F-GB v2 end-to-end smoke script: 2 Daphne instances + Celery worker + Celery beat.

Run from the `backend/` directory (worktree Postgres & Redis running):

    cd backend && uv run python ../loadtest/smoke/gb_e2e.py --guests 30 --users 2 --questions 3

Safety:
- Refuses main DB `campus` and Redis DB 0.
- Always terminates spawned processes and removes test users, event rows, and Redis keys.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import os
import random
import secrets
import signal
import struct
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from asgiref.sync import sync_to_async

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from apps.accounts.models import User, UserRole  # noqa: E402
from apps.common.redis import delete_by_prefix, get_redis, rkey  # noqa: E402
from apps.goldenbell import redis_lua as gb  # noqa: E402
from apps.goldenbell.models import GbAnswer, GbEvent, GbParticipant  # noqa: E402


def log(message: str) -> None:
    print(f"[gb-e2e {time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


# --- Minimal RFC 6455 asyncio WebSocket client (zero extra dependencies) --------------------


class SimpleWebSocket:
    """Lightweight RFC 6455 client supporting text, close, and ping/pong frames."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self.close_code: int | None = None
        self.closed = False

    @classmethod
    async def connect(
        cls,
        url: str,
        *,
        origin: str,
        timeout: float = 10.0,
    ) -> SimpleWebSocket:
        parsed = urlsplit(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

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

    async def send_json(self, obj: dict[str, Any]) -> None:
        if self.closed:
            return
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._writer.write(self._encode_frame(0x1, data))
        await self._writer.drain()

    async def recv_json(self, *, timeout: float = 15.0) -> dict[str, Any] | None:
        """Return next JSON dict, or None when cleanly closed."""
        while True:
            try:
                head = await asyncio.wait_for(self._reader.readexactly(2), timeout=timeout)
            except (asyncio.IncompleteReadError, ConnectionError):
                self.closed = True
                return None
            opcode = head[0] & 0x0F
            masked = bool(head[1] & 0x80)
            length = head[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", await self._reader.readexactly(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", await self._reader.readexactly(8))[0]
            mask = await self._reader.readexactly(4) if masked else b""
            payload = await self._reader.readexactly(length) if length else b""
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))

            if opcode == 0x8:  # close
                if len(payload) >= 2:
                    self.close_code = struct.unpack("!H", payload[:2])[0]
                self.closed = True
                with contextlib.suppress(Exception):
                    self._writer.write(self._encode_frame(0x8, payload[:2]))
                    await self._writer.drain()
                return None
            if opcode == 0x9:  # ping
                self._writer.write(self._encode_frame(0xA, payload))
                await self._writer.drain()
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x1:  # text
                return json.loads(payload.decode("utf-8"))

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                self._writer.write(self._encode_frame(0x8, struct.pack("!H", 1000)))
                await self._writer.drain()
        with contextlib.suppress(Exception):
            self._writer.close()
            await self._writer.wait_closed()


# --- Smoke orchestration --------------------------------------------------------------------


def guard_targets() -> tuple[str, int]:
    db_name = str(settings.DATABASES["default"].get("NAME", ""))
    redis_url = str(settings.REDIS_URL)
    redis_path = urlsplit(redis_url).path.lstrip("/") or "0"
    redis_db = int(redis_path) if redis_path.isdigit() else 0
    if db_name == "campus" or redis_db == 0:
        raise SystemExit(f"Refusing main DB/Redis (db={db_name}, redis_db={redis_db})")
    return db_name, redis_db


class ProcessGroup:
    def __init__(self) -> None:
        self.procs: list[subprocess.Popen[bytes]] = []
        self.log_files: list[Path] = []

    def spawn(self, name: str, cmd: list[str], env: dict[str, str]) -> None:
        log_path = Path(f"/tmp/gb-e2e-{name}-{os.getpid()}.log")
        self.log_files.append(log_path)
        fh = log_path.open("wb")
        proc = subprocess.Popen(
            cmd,
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.procs.append(proc)

    def stop(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGTERM)
        deadline = time.monotonic() + 5.0
        for proc in self.procs:
            remaining = max(0.1, deadline - time.monotonic())
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=remaining)
            if proc.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
        for path in self.log_files:
            with contextlib.suppress(OSError):
                path.unlink()


@dataclass
class PlayerClient:
    label: str
    is_guest: bool
    token: str
    participant_id: int
    ws_url: str
    ws: SimpleWebSocket | None = None
    alive: bool = True
    correct: int = 0
    eliminated_seq: int | None = None
    answers: dict[int, int] = field(default_factory=dict)
    ack_ms: list[float] = field(default_factory=list)
    ended_msg: dict[str, Any] | None = None
    inbox: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    reader_task: asyncio.Task[None] | None = None

    async def start_reader(self) -> None:
        assert self.ws is not None
        while True:
            msg = await self.ws.recv_json(timeout=60.0)
            if msg is None:
                return
            await self.inbox.put(msg)

    async def wait_for(self, msg_type: str, *, seq: int | None = None, timeout: float = 15.0):
        deadline = time.monotonic() + timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(f"{self.label} timed out waiting for {msg_type} seq={seq}")
            msg = await asyncio.wait_for(self.inbox.get(), timeout=rem)
            if msg.get("type") == "eliminated":
                self.alive = False
                self.eliminated_seq = int(msg["seq"])
            if msg.get("type") == "ended":
                self.ended_msg = msg
            if msg.get("type") == msg_type and (seq is None or msg.get("seq") == seq):
                return msg


async def wait_http_ready(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):
                r = await client.get(f"{url}/api/v1/health/ready")
                if r.status_code == 200:
                    return
            await asyncio.sleep(0.3)
    raise RuntimeError(f"Server did not become ready: {url}")


async def run(args: argparse.Namespace) -> int:
    db_name, redis_db = guard_targets()
    rng = random.Random(args.seed)
    run_tag = secrets.token_hex(4)

    base_port = int(os.environ.get("BACKEND_PORT", "8030"))
    port1 = base_port
    port2 = base_port + 6
    origin = settings.DOMAIN

    procs = ProcessGroup()
    created_user_ids: list[int] = []
    event_id: int | None = None
    guest_tokens: list[str] = []
    guest_ids: list[str] = []
    e2e_prefix: str | None = None
    host_ws: SimpleWebSocket | None = None
    players: list[PlayerClient] = []
    host_stats_samples: list[dict[str, Any]] = []
    host_reader_task: asyncio.Task[None] | None = None

    started = time.monotonic()
    try:
        # 1. Create demo event via management command `gb_create_demo`
        demo_proc = subprocess.run(
            [
                sys.executable,
                "manage.py",
                "gb_create_demo",
                "--questions",
                str(args.questions),
                "--time-limit-sec",
                str(args.time_limit),
                "--title",
                f"E2E 골든벨 {run_tag}",
                "--force",
            ],
            cwd=str(BACKEND_DIR),
            capture_output=True,
            text=True,
            check=True,
        )
        event_id = int(demo_proc.stdout.strip().splitlines()[-1])
        log(f"created demo event_id={event_id} (db={db_name}, redis_db={redis_db})")

        # 2. Seed ephemeral admin + logged-in users
        admin_pw = secrets.token_urlsafe(16) + "A1"
        admin_email = f"gb-admin-{run_tag}@example.com"
        admin = await sync_to_async(User.objects.create_user)(
            email=admin_email,
            password=admin_pw,
            nickname=f"ga{run_tag[:6]}",
            role=UserRole.ADMIN,
        )
        created_user_ids.append(admin.id)

        user_creds: list[tuple[str, str]] = []
        for idx in range(args.users):
            u_pw = secrets.token_urlsafe(16) + "A1"
            u_email = f"gb-user-{run_tag}-{idx}@example.com"
            u = await sync_to_async(User.objects.create_user)(
                email=u_email,
                password=u_pw,
                nickname=f"gu{idx}{run_tag[:5]}",
            )
            created_user_ids.append(u.id)
            user_creds.append((u_email, u_pw))

        # 3. Spawn 2 Daphne servers + Celery worker + Celery beat
        if not args.no_spawn:
            e2e_prefix = f"e2e:{run_tag}:"
            settings.REDIS_KEY_PREFIX = e2e_prefix
            env = dict(os.environ)
            env["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
            env["GB_ANSWER_GRACE_MS"] = str(args.grace_ms)
            env["REDIS_KEY_PREFIX"] = e2e_prefix
            procs.spawn(
                "daphne1",
                [
                    sys.executable,
                    "-m",
                    "daphne",
                    "--access-log",
                    "/dev/null",
                    "-b",
                    "127.0.0.1",
                    "-p",
                    str(port1),
                    "config.asgi:application",
                ],
                env,
            )
            procs.spawn(
                "daphne2",
                [
                    sys.executable,
                    "-m",
                    "daphne",
                    "--access-log",
                    "/dev/null",
                    "-b",
                    "127.0.0.1",
                    "-p",
                    str(port2),
                    "config.asgi:application",
                ],
                env,
            )
            procs.spawn(
                "celery-worker",
                [
                    sys.executable,
                    "-m",
                    "celery",
                    "-A",
                    "config",
                    "worker",
                    "--concurrency=1",
                    "--pool=solo",
                ],
                env,
            )
            procs.spawn(
                "celery-beat",
                [
                    sys.executable,
                    "-m",
                    "celery",
                    "-A",
                    "config",
                    "beat",
                    "--schedule",
                    f"/tmp/gb-e2e-beat-{os.getpid()}",
                ],
                env,
            )
            await asyncio.gather(
                wait_http_ready(f"http://127.0.0.1:{port1}"),
                wait_http_ready(f"http://127.0.0.1:{port2}"),
            )
            await asyncio.sleep(1.5)

        http_url1 = f"http://127.0.0.1:{port1}"
        ws_bases = [f"ws://127.0.0.1:{port1}", f"ws://127.0.0.1:{port2}"]

        async with httpx.AsyncClient(base_url=f"{http_url1}/api/v1", timeout=15.0) as http:
            # Admin login
            r_login = await http.post(
                "/auth/login",
                json={"email": admin_email, "password": admin_pw},
            )
            r_login.raise_for_status()
            admin_token = r_login.json()["data"]["access_token"]
            admin_headers = {"Authorization": f"Bearer {admin_token}"}

            # Fetch admin event detail for answer keys
            r_detail = await http.get(
                f"/admin/golden-bell/events/{event_id}",
                headers=admin_headers,
            )
            r_detail.raise_for_status()
            questions = r_detail.json()["data"]["questions"]

            # Start event
            r_start = await http.post(
                f"/admin/golden-bell/events/{event_id}/start",
                headers=admin_headers,
            )
            r_start.raise_for_status()

            # Host join + WS connect on daphne1
            r_hjoin = await http.post(
                f"/golden-bell/events/{event_id}/join",
                json={"mode": "host"},
                headers=admin_headers,
            )
            r_hjoin.raise_for_status()
            host_ws_path = r_hjoin.json()["data"]["ws_path"]
            host_ws = await SimpleWebSocket.connect(f"{ws_bases[0]}{host_ws_path}", origin=origin)
            first_host = await host_ws.recv_json(timeout=10.0)
            assert first_host is not None and first_host["type"] == "state"

            async def _drain_host() -> None:
                assert host_ws is not None
                while True:
                    msg = await host_ws.recv_json(timeout=60.0)
                    if msg is None:
                        return
                    if msg.get("type") == "host_stats":
                        host_stats_samples.append(msg)

            host_reader_task = asyncio.create_task(_drain_host())

            # Join logged-in users + guests, split across daphne1 & daphne2
            for idx, (u_email, u_pw) in enumerate(user_creds):
                r_ul = await http.post("/auth/login", json={"email": u_email, "password": u_pw})
                r_ul.raise_for_status()
                tok = r_ul.json()["data"]["access_token"]
                r_j = await http.post(
                    f"/golden-bell/events/{event_id}/join",
                    json={"mode": "player"},
                    headers={"Authorization": f"Bearer {tok}"},
                )
                r_j.raise_for_status()
                jd = r_j.json()["data"]
                ws_base = ws_bases[idx % 2]
                players.append(
                    PlayerClient(
                        label=f"user-{idx}",
                        is_guest=False,
                        token=tok,
                        participant_id=jd["participant"]["id"],
                        ws_url=f"{ws_base}{jd['ws_path']}",
                    )
                )

            for idx in range(args.guests):
                r_g = await http.post("/auth/guest", json={"nickname": f"손님{idx:02d}"})
                r_g.raise_for_status()
                g_data = r_g.json()["data"]
                g_tok = g_data["guest_token"]
                guest_tokens.append(g_tok)
                if g_data.get("guest_id"):
                    guest_ids.append(str(g_data["guest_id"]))
                r_j = await http.post(
                    f"/golden-bell/events/{event_id}/join",
                    json={"mode": "player"},
                    headers={"Authorization": f"Bearer {g_tok}"},
                )
                r_j.raise_for_status()
                jd = r_j.json()["data"]
                ws_base = ws_bases[(args.users + idx) % 2]
                players.append(
                    PlayerClient(
                        label=f"guest-{idx}",
                        is_guest=True,
                        token=g_tok,
                        participant_id=jd["participant"]["id"],
                        ws_url=f"{ws_base}{jd['ws_path']}",
                    )
                )

            # Connect all players concurrently
            async def _connect_player(p: PlayerClient) -> None:
                p.ws = await SimpleWebSocket.connect(p.ws_url, origin=origin)
                init_msg = await p.ws.recv_json(timeout=10.0)
                assert init_msg is not None and init_msg["type"] == "state"
                p.reader_task = asyncio.create_task(p.start_reader())

            await asyncio.gather(*(_connect_player(p) for p in players))
            log(f"connected {len(players)} players across 2 Daphne servers + 1 host")

            # Wait briefly so both daphne instances run their 1s stats tick
            await asyncio.sleep(2.2)

            # Run each question round: next -> answers -> deadline+grace -> reveal
            for q in questions:
                seq = int(q["seq"])
                correct_idx = int(q["answer"])
                choice_count = len(q["choices"])

                r_next = await http.post(
                    f"/admin/golden-bell/events/{event_id}/next",
                    headers=admin_headers,
                )
                r_next.raise_for_status()

                await asyncio.gather(*(p.wait_for("question", seq=seq) for p in players))

                async def _answer(
                    p: PlayerClient,
                    *,
                    round_seq: int = seq,
                    round_correct: int = correct_idx,
                    round_choices: int = choice_count,
                ) -> None:
                    if not p.alive:
                        return
                    assert p.ws is not None
                    roll = rng.random()
                    if roll < 0.10:
                        return  # simulate non-answer -> eliminated at reveal
                    if roll < 0.78:
                        choice = round_correct
                    else:
                        wrong_choices = [c for c in range(round_choices) if c != round_correct]
                        choice = rng.choice(wrong_choices)
                    aid = str(uuid.uuid4())
                    t0 = time.monotonic()
                    await p.ws.send_json(
                        {
                            "type": "answer",
                            "seq": round_seq,
                            "answer": choice,
                            "answer_id": aid,
                        }
                    )
                    ack = await p.wait_for("ack", seq=round_seq)
                    assert ack["answer_id"] == aid
                    p.ack_ms.append((time.monotonic() - t0) * 1000.0)
                    p.answers[round_seq] = choice
                    if choice == round_correct:
                        p.correct += 1

                await asyncio.gather(*(_answer(p) for p in players))

                # Wait past deadline + grace and reveal
                await asyncio.sleep(args.time_limit + (args.grace_ms / 1000.0) + 0.3)
                while True:
                    r_rev = await http.post(
                        f"/admin/golden-bell/events/{event_id}/reveal",
                        headers=admin_headers,
                    )
                    if r_rev.status_code == 409 and (
                        r_rev.json().get("error", {}).get("details", {}).get("reason")
                        == "not_closed"
                    ):
                        await asyncio.sleep(0.2)
                        continue
                    r_rev.raise_for_status()
                    break

                await asyncio.gather(*(p.wait_for("board") for p in players))
                survivors = sum(p.alive for p in players)
                log(f"round seq={seq} revealed survivors={survivors}/{len(players)}")

            # End event -> every player gets `ended` + close 1000
            r_end = await http.post(
                f"/admin/golden-bell/events/{event_id}/end",
                headers=admin_headers,
            )
            r_end.raise_for_status()
            await asyncio.gather(*(p.wait_for("ended") for p in players))
            for p in players:
                if p.reader_task is not None:
                    await asyncio.wait_for(p.reader_task, timeout=5.0)

            # Poll /results until Celery finalize_event finishes
            results_data: dict[str, Any] | None = None
            poll_deadline = time.monotonic() + 15.0
            sample_player = players[0]
            while time.monotonic() < poll_deadline:
                r_res = await http.get(
                    f"/golden-bell/events/{event_id}/results?limit=100",
                    headers={"Authorization": f"Bearer {sample_player.token}"},
                )
                if r_res.status_code == 200:
                    results_data = r_res.json()["data"]
                    break
                assert r_res.status_code == 409
                await asyncio.sleep(0.25)
            assert results_data is not None, "results did not finalize within 15s"

            # Verify rankings, scores, eliminations, DB answers, and host_stats
            rankings = results_data["rankings"]
            by_pid = {p.participant_id: p for p in players}
            assert len(rankings) == len(players)
            for r in rankings:
                p = by_pid[r["participant_id"]]
                assert r["score"] == p.correct
                assert p.ended_msg is not None and p.ended_msg["score"] == r["score"]

            me = results_data["me"]
            assert me is not None
            assert me["participant_id"] == sample_player.participant_id
            assert me["score"] == sample_player.correct
            assert me["eliminated_at_seq"] == sample_player.eliminated_seq

            # Check DB persistence
            def _read_db_checks() -> tuple[GbEvent, int, dict[int, int | None]]:
                ev_row = GbEvent.objects.get(pk=event_id)
                ans_cnt = GbAnswer.objects.filter(participant__event_id=event_id).count()
                elims = dict(
                    GbParticipant.objects.filter(event_id=event_id).values_list(
                        "id", "eliminated_at_seq"
                    )
                )
                return ev_row, ans_cnt, elims

            ev_db, stored_answers, elim_map = await sync_to_async(_read_db_checks)()
            assert ev_db.status == "ended" and ev_db.finalized_at is not None
            total_acked = sum(len(p.answers) for p in players)
            assert stored_answers == total_acked, f"{stored_answers} != {total_acked}"
            for pid, elim_seq in elim_map.items():
                assert elim_seq == by_pid[pid].eliminated_seq

            # Check Redis TTL and host_stats.servers == 2
            client = get_redis()
            state_ttl = client.ttl(gb.GbKeys(event_id).state)
            assert 0 < state_ttl <= gb.EVENT_TTL_SEC

            max_servers = max((h["servers"] for h in host_stats_samples), default=0)
            max_online = max((h["online"] for h in host_stats_samples), default=0)
            assert max_servers == 2, f"Expected host_stats.servers == 2, got {max_servers}"
            assert max_online == len(players), (
                f"Expected online == {len(players)}, got {max_online}"
            )

            acks = sorted(ms for p in players for ms in p.ack_ms)
            summary = {
                "result": "PASS",
                "event_id": event_id,
                "players": len(players),
                "guests": args.guests,
                "users": args.users,
                "questions": len(questions),
                "acked_answers": total_acked,
                "db_answers": stored_answers,
                "survivors": sum(p.alive for p in players),
                "ack_ms_p50": round(acks[len(acks) // 2], 1) if acks else None,
                "ack_ms_p95": round(acks[int(len(acks) * 0.95) - 1], 1) if acks else None,
                "host_stats_samples": len(host_stats_samples),
                "host_stats_servers": max_servers,
                "host_stats_online": max_online,
                "elapsed_sec": round(time.monotonic() - started, 1),
                "top3": rankings[:3],
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0
    finally:
        if host_reader_task is not None and not host_reader_task.done():
            host_reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await host_reader_task
        if host_ws is not None:
            await host_ws.close()
        for p in players:
            if p.reader_task is not None and not p.reader_task.done():
                p.reader_task.cancel()
            if p.ws is not None:
                await p.ws.close()
        procs.stop()

        # Clean up DB rows, Redis keys created by this run, and temp beat file (L8)
        def _cleanup_db_and_redis() -> None:
            rclient = get_redis()
            if e2e_prefix is not None:
                delete_by_prefix(e2e_prefix)
            elif event_id is not None:
                keys = gb.GbKeys(event_id).expiring_keys(args.questions)
                keys.extend(list(rclient.scan_iter(match=rkey("gb", event_id, "stats", "*"))))
                for tok in guest_tokens:
                    keys.append(rkey("guest", tok))
                for uid in created_user_ids:
                    keys.append(rkey("rl", gb.JOIN_RATE_SCOPE, f"u:{uid}"))
                for gid in guest_ids:
                    keys.append(rkey("rl", gb.JOIN_RATE_SCOPE, f"g:{gid}"))
                if keys:
                    rclient.delete(*set(keys))

            if args.cleanup_kombu:
                rclient.delete(
                    "_kombu.binding.celery",
                    "_kombu.binding_deadlines",
                    "_kombu.binding_permanent.celery",
                )

            if event_id is not None:
                GbEvent.objects.filter(pk=event_id).delete()
            if created_user_ids:
                if e2e_prefix is None:
                    from apps.accounts import sessions as auth_sessions

                    for uid in created_user_ids:
                        auth_sessions.revoke_all_sessions(uid)
                User.objects.filter(pk__in=created_user_ids).delete()

        await sync_to_async(_cleanup_db_and_redis)()
        for beat_file in Path("/tmp").glob(f"gb-e2e-beat-{os.getpid()}*"):
            with contextlib.suppress(OSError):
                beat_file.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Golden Bell v2 E2E smoke test")
    parser.add_argument("--guests", type=int, default=30)
    parser.add_argument("--users", type=int, default=2)
    parser.add_argument("--questions", type=int, default=3)
    parser.add_argument("--time-limit", type=int, default=5)
    parser.add_argument("--grace-ms", type=int, default=300)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--no-spawn", action="store_true")
    parser.add_argument(
        "--cleanup-kombu",
        action="store_true",
        help="Remove Celery kombu binding keys (only when no other worker shares this Redis DB).",
    )
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
