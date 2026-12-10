"""Golden bell WebSocket (F-GB) against real uvicorn servers and the test Redis DB.

Core (start/join/next/reveal/end + broadcast) and the Worker (grading) are simulated with
the shared Lua scripts in ``campus_common.golden_bell``, so the servers see the real keys.
"""

import asyncio
import json
import uuid
from typing import Any

import pytest
from redis.asyncio import Redis
from tests.conftest import ORIGIN, expect_close, fast_config, send_json, ws_connect
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app.golden_bell import messages as m
from app.golden_bell.hub import p95
from app.ws.protocol import ProtocolError
from campus_common import golden_bell as gb

EVENT_ID = 7
QUESTIONS = [
    ("choice", ["A", "B", "C"], 1, "B가 맞다"),
    ("ox", ["O", "X"], 1, "거짓"),
]


class Sim:
    """Core + Worker, the Redis side only."""

    def __init__(self, redis: Redis, event_id: int = EVENT_ID) -> None:
        self.redis = redis
        self.event_id = event_id
        self.k = gb.GbKeys(event_id)
        self.scripts = gb.GbScripts.register(redis)

    async def start(self) -> None:
        pairs: list[Any] = []
        for seq, (_kind, _choices, idx, _exp) in enumerate(QUESTIONS, start=1):
            pairs += [seq, idx]
        k = self.k
        await self.scripts.start(
            keys=[
                k.state,
                k.answer_key,
                k.alive,
                k.board,
                k.nick,
                k.eliminated,
                k.answers,
                k.instances,
                gb.GB_ACTIVE_KEY,
            ],
            args=[
                self.event_id,
                len(QUESTIONS),
                10_000,
                500,
                1_700_000_000_000,
                "gb-grader",
                *pairs,
            ],
        )
        await gb.publish(self.redis, self.event_id, "state", 0)

    async def ticket(self, pid: int | None, nickname: str = "") -> str:
        ticket = uuid.uuid4().hex
        role = gb.Role.HOST if pid is None else gb.Role.PLAYER
        result = await self.scripts.join(
            keys=[self.k.state, self.k.alive, self.k.board, self.k.nick, gb.ticket_key(ticket)],
            args=[
                "" if pid is None else pid,
                nickname or f"p{pid}",
                gb.GbTicket(self.event_id, pid, role).encode(),
                30,
            ],
        )
        assert result[0] == "ok", result
        return ticket

    async def next(self, publish: bool = True) -> int:
        state = await gb.read_state(self.redis, self.event_id)
        assert state is not None
        kind, choices, _idx, _exp = QUESTIONS[state.seq]
        question = gb.public_question(state.seq + 1, kind, f"문제 {state.seq + 1}", choices)
        result = await self.scripts.next(
            keys=[self.k.state], args=[state.seq, gb.dump_json(question), len(choices)]
        )
        assert result[0] == "ok", result
        if publish:
            await gb.publish(self.redis, self.event_id, "question", int(result[1]))
        return int(result[1])

    async def grade_all(self) -> None:
        k = self.k
        for _id, fields in await self.redis.xrange(k.answers):
            if fields.get("kind") == "answer":
                msg = gb.parse_answer_message(fields)
                await self.scripts.grade(
                    keys=[k.graded(msg.seq), k.correct(msg.seq), k.board, k.answer_key],
                    args=[msg.participant_id, msg.seq, msg.answer, msg.latency_ms],
                )

    async def close(self) -> None:
        now = await gb.redis_time_ms(self.redis)
        await self.redis.hset(self.k.state, mapping={"deadline_ts": now - 5_000})

    async def reveal(self) -> dict[str, Any]:
        state = await gb.read_state(self.redis, self.event_id)
        assert state is not None
        seq = state.seq
        _kind, _choices, idx, explanation = QUESTIONS[seq - 1]
        k = self.k
        result = await self.scripts.reveal(
            keys=[
                k.state,
                k.alive,
                k.eliminated,
                k.answered(seq),
                k.graded(seq),
                k.failed(seq),
                k.correct(seq),
                k.dist(seq),
            ],
            args=[seq, idx, explanation],
        )
        assert result[0] == "ok", result
        await gb.publish(self.redis, self.event_id, "reveal", seq)
        return json.loads(result[1])

    async def end(self) -> None:
        result = await self.scripts.end(keys=[self.k.state, self.k.answers])
        assert result[0] == "ok", result
        await gb.publish(self.redis, self.event_id, "ended", int(result[1]))


def gb_url(server: Any, ticket: str | None, event_id: int = EVENT_ID) -> str:
    query = "" if ticket is None else f"?ticket={ticket}"
    return server.url(f"/rt/v1/golden-bell/{event_id}{query}")


async def recv(ws: ClientConnection, timeout: float = 3.0) -> dict[str, Any]:
    return json.loads(await asyncio.wait_for(ws.recv(), timeout))


async def recv_type(ws: ClientConnection, msg_type: str, timeout: float = 3.0) -> dict[str, Any]:
    """Next message of ``msg_type``, skipping others (hosts get host_stats/board every tick)."""
    async with asyncio.timeout(timeout):
        while True:
            message = json.loads(await ws.recv())
            if message["type"] == msg_type:
                return message


async def answer(ws: ClientConnection, seq: int, idx: int, answer_id: str | None = None) -> str:
    answer_id = answer_id or str(uuid.uuid4())
    await send_json(ws, {"type": "answer", "seq": seq, "answer": idx, "answer_id": answer_id})
    return answer_id


async def ready(server: Any) -> None:
    async with asyncio.timeout(5):
        await server.runtime.golden_bell.subscribed.wait()


@pytest.fixture
async def sim(redis: Redis) -> Sim:
    s = Sim(redis)
    await s.start()
    return s


# --- admission ------------------------------------------------------------------------------


async def test_ticket_checks(server_factory: Any, sim: Sim, redis: Redis) -> None:
    async with server_factory() as server:
        for ticket in (None, "unknown-ticket", "x" * 200):
            ws = await ws_connect(gb_url(server, ticket))
            assert await expect_close(ws) == (4401, "invalid_ticket")
        ticket = await sim.ticket(1)
        ws = await ws_connect(gb_url(server, ticket, event_id=8))  # another event
        assert await expect_close(ws) == (4403, "forbidden")
        ws = await ws_connect(gb_url(server, ticket))  # GETDEL: used once already
        assert await expect_close(ws) == (4401, "invalid_ticket")
        await redis.set(gb.ticket_key("bad"), '{"event_id": 7, "role": "player"}')
        ws = await ws_connect(gb_url(server, "bad"))
        assert await expect_close(ws) == (4401, "invalid_ticket")
        ticket = await sim.ticket(2)
        ws = await ws_connect(gb_url(server, ticket, event_id=0))
        assert await expect_close(ws) == (4403, "forbidden")
        with pytest.raises(InvalidStatus) as excinfo:  # Origin first (HTTP 403), ticket kept
            await ws_connect(gb_url(server, await sim.ticket(3)), origin="http://evil.test")
        assert excinfo.value.response.status_code == 403


async def test_initial_state_question_answer_flow(server_factory: Any, sim: Sim) -> None:
    async with server_factory() as server:
        await ready(server)
        player = await ws_connect(gb_url(server, await sim.ticket(1, "홍길동")))
        other = await ws_connect(gb_url(server, await sim.ticket(2)))
        host = await ws_connect(gb_url(server, await sim.ticket(None)))
        state = await recv(player)
        assert state["type"] == "state"
        assert {k: state[k] for k in ("event_id", "phase", "seq", "question_count")} == {
            "event_id": EVENT_ID,
            "phase": "waiting",
            "seq": 0,
            "question_count": 2,
        }
        assert state["deadline_ts"] is None and state["answer_grace_ms"] == 500
        assert state["starts_at"] == 1_700_000_000_000 and state["role"] == "player"
        assert state["me"] == {
            "participant_id": 1,
            "nickname": "홍길동",
            "alive": True,
            "score": 0,
            "answered": False,
        }
        assert isinstance(state["server_ts"], int) and state["alive"] == 2
        await recv(other)
        host_state = await recv_type(host, "state")
        assert host_state["role"] == "host" and host_state["me"] is None

        seq = await sim.next()
        question = await recv(player)
        assert question["type"] == "question"
        assert set(question) == {
            "type",
            "seq",
            "question_count",
            "kind",
            "body",
            "choices",
            "time_limit_ms",
            "deadline_ts",
            "server_ts",
        }  # no answer, no explanation
        assert question["seq"] == seq == 1 and question["choices"] == ["A", "B", "C"]
        assert question["time_limit_ms"] == 10_000
        assert (await recv_type(host, "question"))["seq"] == 1
        assert (await recv(other))["type"] == "question"

        first = await answer(player, 1, 1)
        assert await recv(player) == {"type": "ack", "answer_id": first, "seq": 1}
        await answer(player, 1, 1, first.upper())  # resend (any UUID spelling): ack again
        assert await recv(player) == {"type": "ack", "answer_id": first.upper(), "seq": 1}
        second = await answer(player, 1, 0)
        assert await recv(player) == {
            "type": "rejected",
            "answer_id": second,
            "seq": 1,
            "reason": "already_answered",
        }
        for seq_, idx, reason in (
            (1, 3, "invalid_answer"),
            (2, 0, "stale_seq"),
            (10**30, 0, "stale_seq"),
        ):
            aid = await answer(other, seq_, idx)
            assert await recv(other) == {
                "type": "rejected",
                "answer_id": aid,
                "seq": seq_,
                "reason": reason,
            }
        aid = await answer(host, 1, 1)
        rejected = await recv_type(host, "rejected")
        assert rejected["reason"] == "not_player" and rejected["answer_id"] == aid

        await send_json(player, {"type": "ping"})
        assert (await recv(player))["type"] == "pong"
        await send_json(player, {"type": "answer", "seq": 1, "answer": 1, "answer_id": "x"})
        assert await expect_close(player) == (4400, "bad_message")
        await send_json(other, {"type": "answer", "seq": True, "answer": 1, "answer_id": first})
        assert await expect_close(other) == (4400, "bad_message")
        await host.close()


async def test_answer_after_deadline_plus_grace_is_closed(server_factory: Any, sim: Sim) -> None:
    async with server_factory() as server:
        await ready(server)
        ws = await ws_connect(gb_url(server, await sim.ticket(1)))
        await recv(ws)
        await sim.next()
        await recv(ws)
        now = await gb.redis_time_ms(sim.redis)
        await sim.redis.hset(sim.k.state, mapping={"deadline_ts": now - 400})  # within grace
        await answer(ws, 1, 0)
        assert (await recv(ws))["type"] == "ack"
        await sim.redis.hset(sim.k.state, mapping={"deadline_ts": now - 600})
        ws2 = await ws_connect(gb_url(server, await sim.ticket(2)))
        state = await recv(ws2)
        assert state["phase"] == "closed"  # computed from Redis TIME, never stored
        assert (await recv(ws2))["type"] == "question"
        assert (await recv(ws2))["type"] == "board"  # seq >= 1
        await answer(ws2, 1, 0)  # time is checked before survival: closed, not eliminated
        assert (await recv(ws2))["reason"] == "closed"
        await ws.close()
        await ws2.close()


# --- reveal, eliminated, board, ended -------------------------------------------------------


async def test_reveal_eliminated_board_and_ended(server_factory: Any, sim: Sim) -> None:
    async with server_factory() as server:
        await ready(server)
        winner = await ws_connect(gb_url(server, await sim.ticket(1, "승자")))
        loser = await ws_connect(gb_url(server, await sim.ticket(2, "패자")))
        loser_tab = await ws_connect(gb_url(server, await sim.ticket(2)))  # 2nd connection
        for ws in (winner, loser, loser_tab):
            assert (await recv(ws))["type"] == "state"
        await sim.next()
        for ws in (winner, loser, loser_tab):
            assert (await recv(ws))["type"] == "question"
        await answer(winner, 1, 1)
        await answer(loser, 1, 0)
        assert (await recv(winner))["type"] == "ack"
        assert (await recv(loser))["type"] == "ack"
        await sim.grade_all()
        await sim.close()
        await sim.reveal()

        reveal = await recv(winner)
        assert reveal["type"] == "reveal"
        assert {k: reveal[k] for k in ("seq", "answer", "explanation", "distribution")} == {
            "seq": 1,
            "answer": 1,
            "explanation": "B가 맞다",
            "distribution": [1, 1, 0],
        }
        assert (reveal["answered"], reveal["correct"], reveal["eliminated"], reveal["alive"]) == (
            2,
            1,
            1,
            1,
        )
        board = await recv(winner)
        assert board["type"] == "board" and board["participants"] == 2
        assert board["top"][0]["nickname"] == "승자" and board["top"][0]["rank"] == 1
        assert board["top"][1] == {"rank": 2, "nickname": "패자", "score": 0}
        assert board["me"] == {"rank": 1, "score": 1}
        for ws in (loser, loser_tab):  # every connection of the eliminated participant
            assert (await recv(ws))["type"] == "reveal"
            assert await recv(ws) == {"type": "eliminated", "seq": 1}
            assert (await recv(ws))["me"] == {"rank": 2, "score": 0}

        # reconnect during reveal: state → question → reveal → board
        again = await ws_connect(gb_url(server, await sim.ticket(2)))
        types = [(await recv(again))["type"] for _ in range(4)]
        assert types == ["state", "question", "reveal", "board"]

        await sim.end()
        for ws in (winner, loser, loser_tab, again):
            ended = await recv(ws)
            assert ended["type"] == "ended" and ended["participants"] == 2
            assert await expect_close(ws) == (1000, "event_ended")
        assert ended["rank"] == 2 and ended["score"] == 0

        # joining an ended event (ticket from before the end): state → board → ended → 1000
        await sim.redis.set(
            gb.ticket_key("late"), gb.GbTicket(EVENT_ID, 1, gb.Role.PLAYER).encode()
        )
        late = await ws_connect(gb_url(server, "late"))
        state = await recv(late)
        assert state["phase"] == "ended" and state["deadline_ts"] is None
        assert (await recv(late))["type"] == "board"
        assert await recv(late) == {"type": "ended", "rank": 1, "score": 1, "participants": 2}
        assert await expect_close(late) == (1000, "event_ended")


async def test_lost_broadcast_is_recovered_by_the_tick(server_factory: Any, sim: Sim) -> None:
    async with server_factory(config=fast_config(tick_sec=0.1)) as server:
        await ready(server)
        ws = await ws_connect(gb_url(server, await sim.ticket(1)))
        await recv(ws)
        await sim.next(publish=False)
        question = await recv(ws, timeout=2.0)
        assert question["type"] == "question" and question["seq"] == 1
        # a duplicated or late signal does not resend anything
        await gb.publish(sim.redis, EVENT_ID, "question", 1)
        await gb.publish(sim.redis, EVENT_ID, "state", 0)
        with pytest.raises(TimeoutError):
            await recv(ws, timeout=0.5)
        await ws.close()


# --- several servers ------------------------------------------------------------------------


async def test_two_servers_fan_out_and_host_stats(server_factory: Any, sim: Sim) -> None:
    async with (
        server_factory(instance_id="rt-a") as a,
        server_factory(instance_id="rt-b") as b,
    ):
        await ready(a)
        await ready(b)
        pa = await ws_connect(gb_url(a, await sim.ticket(1)))
        pb = await ws_connect(gb_url(b, await sim.ticket(2)))
        host = await ws_connect(gb_url(a, await sim.ticket(None)))
        await recv(pa)
        await recv(pb)
        await sim.next()
        assert (await recv(pa))["seq"] == 1
        assert (await recv(pb))["seq"] == 1
        await answer(pa, 1, 1)
        await answer(pb, 1, 2)
        await recv(pa)
        await recv(pb)
        async with asyncio.timeout(5):
            while True:
                stats = await recv_type(host, "host_stats")
                if stats["servers"] == 2 and stats["answered"] == 2 and stats["online"] == 2:
                    break
        assert stats["distribution"] == [0, 1, 1] and stats["alive"] == 2
        assert stats["seq"] == 1 and stats["lost"] == 0 and stats["p95_ms"] >= 0
        board = await recv_type(host, "board")
        assert board["me"] is None and board["participants"] == 2
        assert sorted(await sim.redis.zrange(sim.k.instances, 0, -1)) == ["rt-a", "rt-b"]
        for ws in (pa, pb, host):
            await ws.close()


# --- units ----------------------------------------------------------------------------------


def test_parse_answer_formats() -> None:
    good = {"type": "answer", "seq": 1, "answer": 0, "answer_id": str(uuid.uuid4())}
    assert m.parse_answer(good).seq == 1
    assert m.parse_answer({**good, "client_ts": 1.5}).answer == 0
    for bad in (
        {**good, "seq": "1"},
        {**good, "answer": None},
        {**good, "answer": False},
        {**good, "answer_id": "abc"},
        {**good, "answer_id": 12},
        {**good, "client_ts": "now"},
        {"type": "answer"},
    ):
        with pytest.raises(ProtocolError):
            m.parse_answer(bad)
    assert m.parse_answer({**good, "answer": -1}).answer == -1  # a rule, not a format error


def test_top_entries_competition_ranks_and_p95() -> None:
    raw = [("1", 2e7 - 10.0), ("2", 1e7 - 5.0), ("3", 1e7 - 5.0), ("4", 0.0)]
    top = m.top_entries(raw, ["a", "b", "c", None])
    assert [(t["rank"], t["score"]) for t in top] == [(1, 2), (2, 1), (2, 1), (4, 0)]
    assert p95([]) == 0 and p95([5.0]) == 5
    assert p95(float(i) for i in range(1, 101)) == 95


def test_version_steps() -> None:
    def st(phase: str, seq: int) -> gb.GbState:
        return gb.GbState(phase=phase, seq=seq)

    assert m.version(st("waiting", 0)) == (0, 0)
    assert m.version(st("question", 2)) == (2, 1)
    assert m.version(st("reveal", 2)) == (2, 2)
    assert m.version(st("ended", 2)) == (2, 3)
    assert m.parse_event_id("12") == 12
    assert m.parse_event_id("0") is None and m.parse_event_id("x") is None
    assert ORIGIN.startswith("http")


async def test_connection_send_then_close_flushes_first(server_factory: Any, sim: Sim) -> None:
    """``ended`` must reach the client before the 1000 close (queued, then closed)."""
    async with server_factory() as server:
        await ready(server)
        ws = await ws_connect(gb_url(server, await sim.ticket(1)))
        await recv(ws)
        await sim.end()
        assert (await recv(ws))["type"] == "ended"
        with pytest.raises(ConnectionClosed) as info:
            await ws.recv()
        assert info.value.rcvd is not None and info.value.rcvd.code == 1000
