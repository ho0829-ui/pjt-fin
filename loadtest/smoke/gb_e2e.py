"""F-GB end-to-end smoke: Core + 2 Realtime + 2 Worker processes on this worktree's ports.

Run from the worktree root (Postgres/Redis up, worktree DB at ``alembic upgrade head``):

    uv run --directory services/realtime python ../../loadtest/smoke/gb_e2e.py [--players 50]

It only uses this worktree's DB and Redis DB (``.env``: ``DATABASE_URL``, ``REDIS_URL``) and
refuses the main DB ``campus`` and Redis DB 0. Steps:

1. seed a building/experiment with 3 golden-bell questions and an admin user (unique names;
   the admin token is signed in-process with a ``JWT_SECRET`` generated for this run and
   passed only to the spawned processes — with --no-spawn the configured one is used)
2. start Core (CORE_PORT), Realtime x2 (RT_PORT, RT_PORT+6) and Worker x2, unless --no-spawn
3. admin creates + starts an event; N guests (``POST /auth/guest`` → ``join``) connect over WS,
   alternating between the two Realtime servers; the host connects too
4. for each question: ``next`` → every player gets ``question`` → answers (seeded RNG, ~70%
   correct, some never answer) → ``ack`` → deadline + grace → ``reveal`` (409
   grading_pending / not_closed → retry) → ``reveal`` / ``eliminated`` / ``board``
5. ``end`` → every connection gets ``ended`` + close 1000 → ``results`` polled until finalized
6. checks: every player's score and eliminated seq against what the clients saw, ranks in
   (score desc, latency asc) order with ties, ``gb_answers`` rows == acked answers,
   ``host_stats.servers`` == 2, ``finalized_at`` set, ``gb:active`` cleared

Prints a JSON summary; the exit code is 0 only when every check passed.
"""

import argparse
import asyncio
import contextlib
import json
import os
import random
import secrets
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import jwt
from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from campus_common import golden_bell as gb
from campus_common.auth import JWT_ALGORITHM
from campus_common.config import get_settings
from campus_common.db import dispose_engine, get_session_factory
from campus_common.models import (
    Building,
    Experiment,
    GbAnswer,
    GbEvent,
    GbParticipant,
    Question,
    User,
)

ROOT = Path(__file__).resolve().parents[2]
SMOKE_TITLE = "골든벨 스모크"
QUESTIONS = [
    ("choice", ["스택", "큐", "힙"], "큐", "FIFO는 큐"),
    ("ox", None, True, "참"),
    ("predict", ["RR", "SJF", "같다"], "SJF", "짧은 작업 우선"),
]


def log(message: str) -> None:
    print(f"[gb-smoke {time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


# --- setup ----------------------------------------------------------------------------------


def guard_targets() -> tuple[str, int]:
    settings = get_settings()
    db_url = settings.database_url
    if db_url is None:
        raise SystemExit("DATABASE_URL is not set")
    database = make_url(db_url.get_secret_value()).database or ""
    redis_path = make_url(settings.redis_url.get_secret_value()).database or "0"
    redis_db = int(redis_path) if str(redis_path).isdigit() else 0
    if database == "campus" or redis_db == 0:
        raise SystemExit(f"refusing the main DB/Redis (db={database}, redis db={redis_db})")
    return database, redis_db


async def seed(run: str) -> tuple[int, list[int]]:
    """Admin user + 3 golden-bell questions under a building of their own. Returns ids."""
    async with get_session_factory()() as s:
        await s.execute(
            text(
                "INSERT INTO experiment_types (key, name, config_schema) "
                "VALUES ('smoke_gb', 'smoke', '{}'::jsonb) ON CONFLICT (key) DO NOTHING"
            )
        )
        building = Building(
            slug=f"smoke-gb-{run}",
            kind="lab",
            name=f"골든벨 스모크 {run}",
            status="open",
            map_slot=f"smoke-{run}",
            color="#888888",
            sort_order=900,
        )
        s.add(building)
        await s.flush()
        experiment = Experiment(
            slug=f"smoke-gb-{run}",
            building_id=building.id,
            type_key="smoke_gb",
            title="골든벨 스모크",
            config={},
            difficulty=1,
            content_path=f"smoke/{run}.md",
            content_hash="0" * 64,
            status="published",
        )
        s.add(experiment)
        await s.flush()
        questions = [
            Question(
                experiment_id=experiment.id,
                key=f"gb{i}",
                kind=kind,
                body=f"스모크 문제 {i}",
                choices=choices,
                answer=answer,
                hints=["a", "b", "c"],
                explanation=explanation,
                source="content",
                verified=True,
                golden_bell_ok=True,
            )
            for i, (kind, choices, answer, explanation) in enumerate(QUESTIONS, start=1)
        ]
        s.add_all(questions)
        admin = User(
            email=f"gb-smoke-{run}@example.invalid", nickname=f"관리자_{run[:6]}", role="admin"
        )
        s.add(admin)
        await s.commit()
        return admin.id, [q.id for q in questions]


def admin_token(user_id: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=30)).timestamp()),
        "type": "access",
    }
    secret = get_settings().jwt_secret
    if secret is None:
        raise SystemExit("JWT_SECRET is not set")
    return jwt.encode(payload, secret.get_secret_value(), JWT_ALGORITHM)


@dataclass
class Procs:
    items: list[tuple[str, subprocess.Popen[bytes]]] = field(default_factory=list)
    log_dir: Path = field(default_factory=lambda: Path(tempfile.mkdtemp(prefix="gb-smoke-")))

    def spawn(self, name: str, cwd: str, args: list[str]) -> None:
        out = open(self.log_dir / f"{name}.log", "wb")  # the child keeps it; closed at exit
        proc = subprocess.Popen(
            ["uv", "run", "--frozen", *args],
            cwd=ROOT / cwd,
            stdout=out,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        self.items.append((name, proc))

    def stop(self) -> None:
        for _name, proc in self.items:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
        deadline = time.monotonic() + 20
        for _name, proc in self.items:
            try:
                proc.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                proc.kill()

    def check_alive(self) -> None:
        for name, proc in self.items:
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited with {proc.returncode} (logs: {self.log_dir})")


async def wait_http(url: str, procs: Procs, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            procs.check_alive()
            with contextlib.suppress(httpx.HTTPError):
                if (await client.get(url)).status_code == 200:
                    return
            await asyncio.sleep(0.3)
    raise RuntimeError(f"{url} did not come up")


# --- clients --------------------------------------------------------------------------------


@dataclass
class Player:
    index: int
    guest_token: str
    participant_id: int = 0
    ws: ClientConnection | None = None
    rt: int = 0
    alive: bool = True
    answers: dict[int, int] = field(default_factory=dict)  # acked seq -> answer index
    correct: int = 0
    eliminated_seq: int | None = None
    ack_ms: list[float] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)


async def recv(ws: ClientConnection, msg_type: str, timeout: float = 10.0) -> dict[str, Any]:
    async with asyncio.timeout(timeout):
        while True:
            message = json.loads(await ws.recv())
            if message["type"] == msg_type:
                return message


async def connect_ws(base: str, ws_path: str, origin: str) -> ClientConnection:
    return await connect(base + ws_path, origin=origin, open_timeout=10, max_queue=None)  # type: ignore[arg-type]


async def play(p: Player, seq: int, right: int, n_options: int, rng: random.Random) -> None:
    """One player's answer: ~5% never answer, ~70% right, the rest wrong; random delay."""
    roll = rng.random()
    if roll < 0.05:
        return
    idx = right if roll < 0.75 else (right + 1) % n_options
    await asyncio.sleep(rng.random() * 1.5)
    sent = time.monotonic()
    answer_id = str(uuid.uuid4())
    assert p.ws is not None
    await p.ws.send(
        json.dumps({"type": "answer", "seq": seq, "answer": idx, "answer_id": answer_id})
    )
    ack = await recv(p.ws, "ack")
    assert ack["answer_id"] == answer_id, ack
    p.ack_ms.append((time.monotonic() - sent) * 1000)
    p.answers[seq] = idx


async def end_event(http: httpx.AsyncClient, auth: dict[str, str], event_id: int) -> None:
    """End an event and wait (≤ 15 s) for the Worker's final transaction."""
    await http.post(f"/admin/golden-bell/events/{event_id}/end", headers=auth)
    for _ in range(75):
        res = await http.get(f"/golden-bell/events/{event_id}/results")
        if res.status_code == 200:
            return
        await asyncio.sleep(0.2)
    log(f"event {event_id} ended but not finalized yet (the next Worker run finishes it)")


@dataclass
class Check:
    name: str
    ok: bool
    detail: Any = None


async def run(args: argparse.Namespace) -> int:
    if not args.no_spawn:
        # a fresh secret per run for the processes we start (never printed, never written)
        os.environ["JWT_SECRET"] = secrets.token_urlsafe(32)
        get_settings.cache_clear()
    settings = get_settings()
    database, redis_db = guard_targets()
    run_id = secrets.token_hex(4)
    core = f"http://127.0.0.1:{settings.core_port}"
    rt_ports = [settings.rt_port, settings.rt_port + 6]
    rts = [f"ws://127.0.0.1:{p}" for p in rt_ports]
    origin = settings.domain.rstrip("/")
    log(f"run={run_id} db={database} redis_db={redis_db} core={core} rt={rt_ports}")

    admin_id, question_ids = await seed(run_id)
    token = admin_token(admin_id)
    auth = {"Authorization": f"Bearer {token}"}
    redis = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True)
    procs = Procs()
    checks: list[Check] = []
    summary: dict[str, Any] = {"run": run_id, "players": args.players, "logs": str(procs.log_dir)}
    started = time.monotonic()
    live_event: int | None = None
    try:
        if not args.no_spawn:
            procs.spawn(
                "core",
                "services/core",
                [
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(settings.core_port),
                ],
            )
            for i, port in enumerate(rt_ports):
                procs.spawn(
                    f"realtime{i + 1}",
                    "services/realtime",
                    [
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--ws-max-size",
                        "4096",
                    ],
                )
            for i in range(2):
                procs.spawn(f"worker{i + 1}", "services/worker", ["python", "-m", "app"])
            await wait_http(f"{core}/api/v1/health", procs)
            for port in rt_ports:
                await wait_http(f"http://127.0.0.1:{port}/rt/v1/health", procs)
            await asyncio.sleep(1.0)  # Pub/Sub subscriptions
            log(f"services up (logs: {procs.log_dir})")

        async with httpx.AsyncClient(base_url=core + "/api/v1", timeout=15.0) as http:
            res = await http.post(
                "/admin/golden-bell/events",
                headers=auth,
                json={
                    "title": f"{SMOKE_TITLE} {run_id}",
                    "scheduled_at": datetime.now(UTC).isoformat(),
                    "time_limit_sec": args.time_limit,
                    "question_ids": question_ids,
                },
            )
            assert res.status_code == 201, res.text
            event_id = res.json()["data"]["id"]
            res = await http.post(f"/admin/golden-bell/events/{event_id}/start", headers=auth)
            if res.status_code == 409 and res.json()["error"]["details"].get("reason") == (
                "another_live"
            ):
                # only an event an earlier smoke run left behind is ended; anything else stops
                live_id = res.json()["error"]["details"]["live_event_id"]
                other = await http.get(f"/admin/golden-bell/events/{live_id}", headers=auth)
                if not other.json()["data"]["title"].startswith(SMOKE_TITLE):
                    raise RuntimeError(f"another live event in this worktree DB: {res.text}")
                log(f"ending live event {live_id} left by an earlier smoke run")
                await end_event(http, auth, live_id)
                res = await http.post(f"/admin/golden-bell/events/{event_id}/start", headers=auth)
            assert res.status_code == 200, res.text
            summary["event_id"] = event_id
            live_event = event_id
            log(f"event {event_id} live")

            # players: guest → join → WS (alternating servers)
            players: list[Player] = []
            for i in range(args.players):
                while True:  # POST /auth/guest is limited per IP (GUEST_RATE_LIMIT_PER_MIN)
                    g = await http.post("/auth/guest", json={"nickname": f"도전자_{i:02d}"})
                    if g.status_code != 429:
                        break
                    wait = int(g.headers.get("Retry-After", "5"))
                    log(f"guest rate limit after {i} guests — waiting {wait}s")
                    await asyncio.sleep(wait)
                assert g.status_code in (200, 201), g.text
                players.append(Player(i, g.json()["data"]["guest_token"]))

            async def join_and_connect(p: Player) -> None:
                res = await http.post(
                    f"/golden-bell/events/{event_id}/join",
                    headers={"Authorization": f"Bearer {p.guest_token}"},
                )
                assert res.status_code == 200, res.text
                data = res.json()["data"]
                p.participant_id = data["participant"]["id"]
                p.rt = p.index % 2
                p.ws = await connect_ws(rts[p.rt], data["ws_path"], origin)
                state = await recv(p.ws, "state")
                assert state["phase"] == "waiting" and state["me"]["alive"] is True, state

            await asyncio.gather(*(join_and_connect(p) for p in players))
            host_join = await http.post(
                f"/golden-bell/events/{event_id}/join", headers=auth, json={"mode": "host"}
            )
            assert host_join.status_code == 200, host_join.text
            host = await connect_ws(rts[0], host_join.json()["data"]["ws_path"], origin)
            host_stats: list[dict[str, Any]] = []

            async def host_reader() -> None:
                with contextlib.suppress(ConnectionClosed):
                    async for raw in host:
                        message = json.loads(raw)
                        if message["type"] == "host_stats":
                            host_stats.append(message)

            host_task = asyncio.create_task(host_reader())
            log(f"{len(players)} players connected (2 servers) + host")

            rng = random.Random(args.seed)
            reveal_wait: list[float] = []
            for seq in range(1, len(QUESTIONS) + 1):
                res = await http.post(f"/admin/golden-bell/events/{event_id}/next", headers=auth)
                assert res.status_code == 200, res.text
                live = res.json()["data"]
                alive_players = [p for p in players if p.alive]
                questions = await asyncio.gather(
                    *(recv(p.ws, "question") for p in players if p.ws is not None)
                )
                assert all(q["seq"] == seq and "answer" not in q for q in questions)
                kind, choices, answer, _exp = QUESTIONS[seq - 1]
                options = gb.question_choices(kind, choices)
                right = gb.answer_index(kind, choices, answer)

                await asyncio.gather(
                    *(play(p, seq, right, len(options), rng) for p in alive_players)
                )
                # wait for deadline + grace, then reveal (grading_pending / not_closed → retry)
                deadline_at = datetime.fromisoformat(live["deadline_at"])
                grace = live["answer_grace_ms"] / 1000
                await asyncio.sleep(
                    max(0.0, (deadline_at - datetime.now(UTC)).total_seconds() + grace + 0.2)
                )
                t0 = time.monotonic()
                for _attempt in range(30):
                    res = await http.post(
                        f"/admin/golden-bell/events/{event_id}/reveal", headers=auth
                    )
                    if res.status_code == 200:
                        break
                    reason = res.json()["error"]["details"].get("reason")
                    assert reason in ("grading_pending", "not_closed"), res.text
                    await asyncio.sleep(0.3)
                assert res.status_code == 200, res.text
                reveal_wait.append((time.monotonic() - t0) * 1000)
                for p in players:
                    assert p.ws is not None
                    reveal = await recv(p.ws, "reveal")
                    assert reveal["answer"] == right and reveal["seq"] == seq
                    was_alive = p.alive
                    if was_alive and p.answers.get(seq) == right:
                        p.correct += 1
                    elif was_alive:
                        p.alive = False
                        p.eliminated_seq = seq
                        assert (await recv(p.ws, "eliminated"))["seq"] == seq
                    board = await recv(p.ws, "board")
                    assert board["me"]["score"] == p.correct, (board, p.correct)
                survivors = sum(p.alive for p in players)
                log(
                    f"q{seq}: answered={sum(seq in p.answers for p in alive_players)} "
                    f"alive {len(alive_players)} -> {survivors} reveal_wait={reveal_wait[-1]:.0f}ms"
                )

            res = await http.post(f"/admin/golden-bell/events/{event_id}/end", headers=auth)
            assert res.status_code == 200, res.text
            live_event = None
            closes: list[int] = []
            ended_by: dict[int, dict[str, Any]] = {}
            for p in players:
                assert p.ws is not None
                ended_by[p.participant_id] = await recv(p.ws, "ended")
                try:
                    await asyncio.wait_for(p.ws.recv(), 5)
                except ConnectionClosed as exc:
                    closes.append(exc.rcvd.code if exc.rcvd else -1)
            await asyncio.wait_for(host_task, 10)
            checks.append(Check("all players got ended + 1000", closes == [1000] * len(players)))

            # results: 409 not_finalized until the Worker's final transaction
            t0 = time.monotonic()
            not_final = 0
            for _ in range(100):
                res = await http.get(
                    f"/golden-bell/events/{event_id}/results",
                    params={"limit": 100},
                    headers={"Authorization": f"Bearer {players[0].guest_token}"},
                )
                if res.status_code == 200:
                    break
                assert res.json()["error"]["details"]["reason"] == "not_finalized", res.text
                not_final += 1
                await asyncio.sleep(0.2)
            assert res.status_code == 200, res.text
            finalize_ms = (time.monotonic() - t0) * 1000
            results = res.json()["data"]

        by_pid = {p.participant_id: p for p in players}
        rankings = results["rankings"]
        checks.append(Check("participant_count", results["participant_count"] == len(players)))
        score_mismatch = [r for r in rankings if r["score"] != by_pid[r["participant_id"]].correct]
        checks.append(Check("scores match the clients", not score_mismatch, score_mismatch[:3]))
        order_ok = all(
            (a["score"], -a["total_latency_ms"]) >= (b["score"], -b["total_latency_ms"])
            for a, b in zip(rankings, rankings[1:], strict=False)
        )

        def key(r: dict[str, Any]) -> tuple[int, int]:
            return r["score"], r["total_latency_ms"]

        ranks_ok = rankings[0]["rank"] == 1 and all(
            b["rank"] == (a["rank"] if key(a) == key(b) else i + 2)
            for i, (a, b) in enumerate(zip(rankings, rankings[1:], strict=False))
        )
        checks.append(Check("ranking order + competition ranks", order_ok and ranks_ok))
        me = results["me"]
        checks.append(
            Check(
                "results.me (guest)",
                me is not None
                and me["participant_id"] == players[0].participant_id
                and me["score"] == players[0].correct
                and me["eliminated_at_seq"] == players[0].eliminated_seq,
                me,
            )
        )
        ended_ok = all(ended_by[r["participant_id"]]["score"] == r["score"] for r in rankings)
        checks.append(Check("WS ended score == final score", ended_ok))

        async with get_session_factory()() as s:
            stored = await s.scalar(
                select(func.count())
                .select_from(GbAnswer)
                .join(GbParticipant, GbParticipant.id == GbAnswer.participant_id)
                .where(GbParticipant.event_id == event_id)
            )
            event = await s.get(GbEvent, event_id)
            eliminated_in_db = dict(
                (
                    await s.execute(
                        select(GbParticipant.id, GbParticipant.eliminated_at_seq).where(
                            GbParticipant.event_id == event_id
                        )
                    )
                ).all()
            )
        elim_mismatch = [
            (pid, seq, by_pid[pid].eliminated_seq)
            for pid, seq in eliminated_in_db.items()
            if seq != by_pid[pid].eliminated_seq
        ]
        checks.append(Check("eliminated_at_seq (DB) matches", not elim_mismatch, elim_mismatch[:3]))
        acked = sum(len(p.answers) for p in players)
        checks.append(Check("gb_answers rows == acked answers", stored == acked, [stored, acked]))
        checks.append(
            Check(
                "event ended + finalized",
                event is not None and event.status == "ended" and event.finalized_at is not None,
            )
        )
        checks.append(
            Check("gb:active cleared", not await redis.sismember(gb.GB_ACTIVE_KEY, str(event_id)))
        )
        checks.append(
            Check("state TTL set (1 day)", 0 < await redis.ttl(gb.GbKeys(event_id).state) <= 86400)
        )
        servers = max((h["servers"] for h in host_stats), default=0)
        online = max((h["online"] for h in host_stats), default=0)
        checks.append(Check("host_stats servers == 2", servers == 2, servers))
        checks.append(Check("host_stats online == players", online == len(players), online))

        acks = sorted(ms for p in players for ms in p.ack_ms)
        summary.update(
            {
                "elapsed_sec": round(time.monotonic() - started, 1),
                "acked_answers": acked,
                "survivors": sum(p.alive for p in players),
                "ack_ms_p50": round(acks[len(acks) // 2], 1) if acks else None,
                "ack_ms_p95": round(acks[int(len(acks) * 0.95) - 1], 1) if acks else None,
                "reveal_wait_ms": [round(x) for x in reveal_wait],
                "results_not_finalized_polls": not_final,
                "finalize_wait_ms": round(finalize_ms),
                "host_stats_samples": len(host_stats),
                "host_stats_max": {
                    "servers": servers,
                    "online": online,
                    "answers_per_sec": max((h["answers_per_sec"] for h in host_stats), default=0),
                    "p95_ms": max((h["p95_ms"] for h in host_stats), default=0),
                },
                "top3": rankings[:3],
            }
        )
    finally:
        if live_event is not None:  # failed mid-run: do not leave a live event behind
            with contextlib.suppress(Exception):
                async with httpx.AsyncClient(base_url=core + "/api/v1", timeout=15.0) as http:
                    await end_event(http, auth, live_event)
        procs.stop()
        await redis.aclose()
        await dispose_engine()
    summary["checks"] = {
        c.name: c.ok if c.ok else {"ok": False, "detail": c.detail} for c in checks
    }
    ok = all(c.ok for c in checks)
    summary["result"] = "PASS" if ok else "FAIL"
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--players", type=int, default=50)
    parser.add_argument("--time-limit", type=int, default=5, help="seconds per question (5..60)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--no-spawn", action="store_true", help="use services already running")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
