"""F-GB Core: public events, join (login / guest), results, admin events, progression API.

- DB: the session's migrated ``campus_test_*`` DB (tests/conftest.py), tables truncated after
  each test. Redis: a test DB (``CORE_TEST_REDIS_DB``, else 10 + WORKTREE_SLOT % 6), flushed
  per test. Secrets are generated per run.
- Realtime answers and Worker grading are simulated with the shared Lua scripts
  (``campus_common.golden_bell``) so the Core rules are tested against the real Redis logic.
"""

import asyncio
import json
import os
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse, urlsplit, urlunsplit

import httpx
import jsonschema
import pytest
import yaml
from redis.asyncio import Redis
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy import select, text, update

from app.main import app
from app.security.tokens import issue_access_token
from app.services import auth as auth_service
from campus_common import dispose_engine, get_settings
from campus_common import golden_bell as gb
from campus_common.db import get_session_factory
from campus_common.models import (
    Base,
    Building,
    Experiment,
    ExperimentType,
    GbEvent,
    GbParticipant,
    Question,
    User,
)
from campus_common.redis import close_redis, get_redis

API = "/api/v1"
WEB = "http://web.test"
OPENAPI_DIR = Path(__file__).resolve().parents[3] / "docs" / "openapi"
CORE_YAML_URI = (OPENAPI_DIR / "core.yaml").as_uri()
SECRET_EXPLANATION = "SECRET-EXPLANATION-TEXT"


def _retrieve(uri: str) -> Resource:
    path = Path(unquote(urlparse(uri).path))
    raw = path.read_text(encoding="utf-8")
    contents = json.loads(raw) if path.suffix == ".json" else yaml.safe_load(raw)
    return Resource.from_contents(contents, default_specification=DRAFT202012)


def assert_contract(body: Any, schema_name: str) -> None:
    validator = jsonschema.Draft202012Validator(
        {"$ref": f"{CORE_YAML_URI}#/components/schemas/{schema_name}"},
        registry=Registry(retrieve=_retrieve),  # type: ignore[call-arg]
        format_checker=jsonschema.FormatChecker(),
    )
    validator.validate(body)


def _test_redis_url() -> str:
    base = os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()
    override = os.environ.get("CORE_TEST_REDIS_DB")
    db = int(override) if override else 10 + get_settings().worktree_slot % 6
    parts = urlsplit(base)
    current = parts.path.strip("/")
    if current.isdigit() and int(current) == db:
        raise RuntimeError("test Redis DB would be the dev DB; set CORE_TEST_REDIS_DB")
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@dataclass
class Env:
    client: httpx.AsyncClient
    redis: Redis
    q: dict[str, int]
    admin: str
    admin_id: int
    user: str
    user_id: int


async def _seed(session_factory: Any) -> dict[str, int]:
    async with session_factory() as s:
        os_b = Building(
            slug="os",
            kind="lab",
            name="운영체제",
            status="open",
            map_slot="lab-1",
            color="#4F7DF3",
            sort_order=1,
        )
        ds_b = Building(
            slug="ds",
            kind="lab",
            name="자료구조",
            status="open",
            map_slot="lab-4",
            color="#22AA88",
            sort_order=2,
        )
        s.add_all([os_b, ds_b, ExperimentType(key="cpu_scheduler", name="CPU", config_schema={})])
        await s.flush()

        def exp(slug: str, building: Building, status: str = "published") -> Experiment:
            return Experiment(
                slug=slug,
                building_id=building.id,
                type_key="cpu_scheduler",
                title=slug,
                config={},
                difficulty=1,
                content_path=f"content/{slug}.md",
                content_hash="0" * 64,
                status=status,
            )

        cpu, hash_t, draft = exp("cpu", os_b), exp("hash", ds_b), exp("draft", os_b, "draft")
        s.add_all([cpu, hash_t, draft])
        await s.flush()

        def q(e: Experiment, key: str, kind: str, choices: Any, answer: Any, **kw: Any) -> Question:
            return Question(
                experiment_id=e.id,
                key=key,
                kind=kind,
                body=f"{key} 본문",
                choices=choices,
                answer=answer,
                hints=["a", "b", "c"],
                explanation=SECRET_EXPLANATION,
                source="content",
                verified=kw.get("verified", True),
                golden_bell_ok=kw.get("gb", True),
            )

        rows = {
            "choice": q(cpu, "q1", "choice", ["A", "B", "C"], "B"),
            "ox": q(hash_t, "q1", "ox", None, False),
            "predict": q(cpu, "q2", "predict", ["RR", "SJF", "같다"], "RR"),
            "not_gb": q(cpu, "q3", "choice", ["A", "B"], "A", gb=False),
            "unverified": q(cpu, "q4", "choice", ["A", "B"], "A", verified=False),
            "draft": q(draft, "q1", "choice", ["A", "B"], "A"),
        }
        s.add_all(rows.values())
        await s.commit()
        return {name: row.id for name, row in rows.items()}


async def _user(session_factory: Any, role: str = "researcher") -> tuple[int, str]:
    async with session_factory() as s:
        user = User(
            email=f"{uuid.uuid4().hex[:10]}@example.com",
            nickname=f"연구원{secrets.randbelow(999)}",
            role=role,
        )
        s.add(user)
        await s.commit()
        return user.id, issue_access_token(user.id)[0]


@pytest.fixture
async def env(migrated_database_url: str, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Env]:
    await dispose_engine()
    await close_redis()
    monkeypatch.setenv("DATABASE_URL", migrated_database_url)
    monkeypatch.setenv("REDIS_URL", _test_redis_url())
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("DOMAIN", WEB)
    monkeypatch.setenv("GB_ANSWER_GRACE_MS", "500")
    get_settings.cache_clear()
    redis = get_redis()
    await redis.flushdb()
    factory = get_session_factory()
    try:
        q = await _seed(factory)
        admin_id, admin = await _user(factory, "admin")
        user_id, user = await _user(factory)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=WEB) as client:
            yield Env(client, redis, q, admin, admin_id, user, user_id)
    finally:
        tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        async with factory() as s:
            await s.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
            await s.commit()
        await get_redis().flushdb()
        await dispose_engine()
        await close_redis()
        get_settings.cache_clear()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _guest(redis: Redis, nickname: str = "게스트") -> tuple[str, str]:
    session = await auth_service.issue_guest(redis, nickname)
    return session.guest_token, str(session.guest_id)


async def _create(env: Env, names: list[str], **kw: Any) -> dict[str, Any]:
    body = {
        "title": kw.get("title", "테스트 골든벨"),
        "scheduled_at": kw.get("scheduled_at", "2026-12-24T01:00:00Z"),
        "time_limit_sec": kw.get("time_limit_sec", 10),
        "question_ids": [env.q[n] for n in names],
    }
    res = await env.client.post(
        f"{API}/admin/golden-bell/events", json=body, headers=bearer(env.admin)
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


async def _admin(env: Env, event_id: int, action: str) -> httpx.Response:
    return await env.client.post(
        f"{API}/admin/golden-bell/events/{event_id}/{action}", headers=bearer(env.admin)
    )


async def _join(env: Env, event_id: int, token: str, mode: str | None = None) -> httpx.Response:
    kwargs: dict[str, Any] = {"headers": bearer(token)}
    if mode is not None:
        kwargs["json"] = {"mode": mode}
    return await env.client.post(f"{API}/golden-bell/events/{event_id}/join", **kwargs)


async def _answer(redis: Redis, event_id: int, pid: int, seq: int, idx: int) -> list[Any]:
    k = gb.GbKeys(event_id)
    return await gb.GbScripts.register(redis).answer(
        keys=[k.state, k.alive, k.answered(seq), k.answers, k.dist(seq)],
        args=[pid, seq, idx, str(uuid.uuid4()), "rt-test"],
    )


async def _grade_all(redis: Redis, event_id: int) -> None:
    """What the Worker does in Redis for each kind=answer entry."""
    k = gb.GbKeys(event_id)
    scripts = gb.GbScripts.register(redis)
    for _id, fields in await redis.xrange(k.answers):
        if fields.get("kind") != "answer":
            continue
        msg = gb.parse_answer_message(fields)
        await scripts.grade(
            keys=[k.graded(msg.seq), k.correct(msg.seq), k.board, k.answer_key],
            args=[msg.participant_id, msg.seq, msg.answer, msg.latency_ms],
        )


async def _close_question(redis: Redis, event_id: int) -> None:
    """Move the deadline (and grace) into the past, as if the time limit had passed."""
    now = await gb.redis_time_ms(redis)
    await redis.hset(gb.GbKeys(event_id).state, mapping={"deadline_ts": now - 5_000})


def _error(res: httpx.Response, status: int, code: str, reason: str | None = None) -> dict:
    assert res.status_code == status, res.text
    err = res.json()["error"]
    assert err["code"] == code
    if reason is not None:
        assert err["details"].get("reason") == reason, err
    return err


# --- public + admin events ------------------------------------------------------------------


async def test_public_events_and_contract(env: Env) -> None:
    first = await _create(env, ["choice", "ox"], scheduled_at="2026-12-24T05:00:00Z")
    second = await _create(env, ["predict"], scheduled_at="2026-12-24T01:00:00Z")
    assert_contract({"data": first}, "GbAdminEventResponse")
    assert first["status"] == "scheduled" and first["question_count"] == 2
    assert first["time_limit_sec"] == 10
    assert first["join_url"] == f"{WEB}/golden-bell/{first['id']}"
    assert [q["answer"] for q in first["questions"]] == [1, 1]  # "B" and ox false -> X
    assert first["questions"][1]["choices"] == ["O", "X"]
    assert first["live"]["phase"] is None and first["live"]["seq"] == 0

    res = await env.client.get(f"{API}/golden-bell/events")
    assert res.status_code == 200
    assert_contract(res.json(), "GbEventListResponse")
    assert [e["id"] for e in res.json()["data"]["events"]] == [second["id"], first["id"]]
    assert (await _admin(env, first["id"], "start")).status_code == 200
    events = (await env.client.get(f"{API}/golden-bell/events")).json()["data"]["events"]
    assert [e["id"] for e in events] == [first["id"], second["id"]]  # live first

    res = await env.client.get(f"{API}/golden-bell/events/{first['id']}")
    assert_contract(res.json(), "GbEventResponse")
    assert SECRET_EXPLANATION not in res.text
    _error(await env.client.get(f"{API}/golden-bell/events/999999"), 404, "NOT_FOUND")
    _error(await env.client.get(f"{API}/golden-bell/events/0"), 400, "VALIDATION_FAILED")
    _error(await env.client.get(f"{API}/golden-bell/events/abc"), 400, "VALIDATION_FAILED")


async def test_admin_create_validation(env: Env) -> None:
    url = f"{API}/admin/golden-bell/events"
    base = {"title": "x", "scheduled_at": "2026-12-24T01:00:00Z"}
    for bad_name, index in (("not_gb", 1), ("unverified", 1), ("draft", 1)):
        res = await env.client.post(
            url,
            json={**base, "question_ids": [env.q["choice"], env.q[bad_name]]},
            headers=bearer(env.admin),
        )
        err = _error(res, 400, "VALIDATION_FAILED")
        assert err["details"]["errors"][0]["loc"] == ["body", "question_ids", str(index)]
    res = await env.client.post(
        url,
        json={**base, "question_ids": [env.q["choice"], env.q["choice"]]},
        headers=bearer(env.admin),
    )
    assert _error(res, 400, "VALIDATION_FAILED")["details"]["errors"][0]["loc"][-1] == "1"
    for body in (
        {**base, "question_ids": []},
        {**base, "question_ids": [1], "time_limit_sec": 4},
        {**base, "question_ids": [1], "scheduled_at": "2026-12-24T01:00:00"},  # naive
        {**base, "question_ids": [1], "extra": 1},
        {"title": "", "scheduled_at": base["scheduled_at"], "question_ids": [1]},
    ):
        _error(
            await env.client.post(url, json=body, headers=bearer(env.admin)),
            400,
            "VALIDATION_FAILED",
        )


async def test_admin_permissions(env: Env) -> None:
    event = await _create(env, ["choice"])
    guest, _ = await _guest(env.redis)
    paths = [
        ("GET", f"{API}/admin/golden-bell/events"),
        ("GET", f"{API}/admin/golden-bell/events/{event['id']}"),
        ("GET", f"{API}/admin/golden-bell/questions"),
        ("POST", f"{API}/admin/golden-bell/events/{event['id']}/start"),
        ("POST", f"{API}/admin/golden-bell/events/{event['id']}/next"),
        ("POST", f"{API}/admin/golden-bell/events/{event['id']}/reveal"),
        ("POST", f"{API}/admin/golden-bell/events/{event['id']}/end"),
    ]
    for method, path in paths:
        _error(await env.client.request(method, path), 401, "AUTH_REQUIRED")
        _error(await env.client.request(method, path, headers=bearer(guest)), 401, "AUTH_REQUIRED")
        _error(await env.client.request(method, path, headers=bearer(env.user)), 403, "FORBIDDEN")
    # invalid path parameter on the progression API -> 400 (D45 M5)
    _error(await _admin(env, 0, "start"), 400, "VALIDATION_FAILED")
    res = await env.client.post(
        f"{API}/admin/golden-bell/events/abc/reveal", headers=bearer(env.admin)
    )
    _error(res, 400, "VALIDATION_FAILED")


async def test_admin_lists_and_pool_pagination(env: Env) -> None:
    ids = [
        (await _create(env, ["choice"], scheduled_at=f"2026-12-2{i}T01:00:00Z"))["id"]
        for i in range(1, 4)
    ]
    url = f"{API}/admin/golden-bell/events"
    page = (await env.client.get(url, params={"limit": 2}, headers=bearer(env.admin))).json()
    assert_contract(page, "GbAdminEventListResponse")
    assert [e["id"] for e in page["data"]["events"]] == [ids[2], ids[1]]
    cursor = page["meta"]["next_cursor"]
    page2 = (
        await env.client.get(url, params={"limit": 2, "cursor": cursor}, headers=bearer(env.admin))
    ).json()
    assert [e["id"] for e in page2["data"]["events"]] == [ids[0]]
    assert page2["meta"]["next_cursor"] is None
    await _admin(env, ids[0], "start")
    live = (await env.client.get(url, params={"status": "live"}, headers=bearer(env.admin))).json()[
        "data"
    ]["events"]
    assert [e["id"] for e in live] == [ids[0]]
    res = await env.client.get(
        url, params={"cursor": "bm90LWEtY3Vyc29y"}, headers=bearer(env.admin)
    )
    _error(res, 400, "VALIDATION_FAILED")

    pool_url = f"{API}/admin/golden-bell/questions"
    pool = (await env.client.get(pool_url, params={"limit": 2}, headers=bearer(env.admin))).json()
    assert_contract(pool, "GbQuestionPoolResponse")
    got = [q["question_id"] for q in pool["data"]["questions"]]
    cursor = pool["meta"]["next_cursor"]
    rest = (
        await env.client.get(pool_url, params={"cursor": cursor}, headers=bearer(env.admin))
    ).json()
    got += [q["question_id"] for q in rest["data"]["questions"]]
    # os (cpu: q1, q2) then ds (hash: q1); not_gb / unverified / draft are excluded
    assert got == [env.q["choice"], env.q["predict"], env.q["ox"]]
    ds = (
        await env.client.get(pool_url, params={"building_slug": "ds"}, headers=bearer(env.admin))
    ).json()["data"]["questions"]
    assert [q["question_id"] for q in ds] == [env.q["ox"]]
    assert ds[0]["answer"] == 1 and ds[0]["choices"] == ["O", "X"]


# --- start ----------------------------------------------------------------------------------


async def test_start_sets_redis_and_one_live_at_a_time(env: Env) -> None:
    a = await _create(env, ["choice", "ox"])
    b = await _create(env, ["predict"])
    res = await _admin(env, a["id"], "start")
    assert res.status_code == 200, res.text
    assert_contract(res.json(), "GbLiveStateResponse")
    live = res.json()["data"]
    assert live["status"] == "live" and live["phase"] == "waiting" and live["seq"] == 0
    assert live["deadline_at"] is None and live["answer_grace_ms"] == 500

    k = gb.GbKeys(a["id"])
    state = await gb.read_state(env.redis, a["id"])
    assert state is not None and state.question_count == 2 and state.time_limit_ms == 10_000
    assert await env.redis.hgetall(k.answer_key) == {"1": "1", "2": "1"}
    assert await env.redis.sismember(gb.GB_ACTIVE_KEY, str(a["id"]))
    assert [g["name"] for g in await env.redis.xinfo_groups(k.answers)] == ["gb-grader"]

    _error(await _admin(env, a["id"], "start"), 409, "INVALID_STATE", "wrong_phase")
    err = _error(await _admin(env, b["id"], "start"), 409, "INVALID_STATE", "another_live")
    assert err["details"]["live_event_id"] == a["id"]
    for action in ("next", "reveal", "end"):
        _error(await _admin(env, b["id"], action), 409, "INVALID_STATE", "not_live")


async def test_concurrent_start_of_two_events_only_one_wins(env: Env) -> None:
    a = await _create(env, ["choice"])
    b = await _create(env, ["ox"])
    results = await asyncio.gather(_admin(env, a["id"], "start"), _admin(env, b["id"], "start"))
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert loser.json()["error"]["details"]["reason"] == "another_live"
    async with get_session_factory()() as s:
        live = (await s.scalars(select(GbEvent.id).where(GbEvent.status == "live"))).all()
    assert len(live) == 1


# --- join -----------------------------------------------------------------------------------


async def test_join_guest_and_user_idempotent_and_spectator(env: Env) -> None:
    event = await _create(env, ["choice", "ox"])
    eid = event["id"]
    guest, guest_id = await _guest(env.redis, "골든벨도전")
    res = await _join(env, eid, guest)
    _error(res, 409, "INVALID_STATE", "not_live")
    assert res.json()["error"]["details"]["status"] == "scheduled"

    await _admin(env, eid, "start")
    res = await _join(env, eid, guest)
    assert res.status_code == 200, res.text
    assert_contract(res.json(), "GbJoinResponse")
    data = res.json()["data"]
    pid = data["participant"]["id"]
    assert data["role"] == "player" and data["participant"]["alive"] is True
    assert data["participant"] == {
        "id": pid,
        "nickname": "골든벨도전",
        "alive": True,
        "is_guest": True,
    }
    assert data["ws_path"] == f"/rt/v1/golden-bell/{eid}?ticket={data['ticket']}"
    assert data["event"]["participant_count"] == 1
    ticket = json.loads(await env.redis.get(gb.ticket_key(data["ticket"])))
    assert ticket == {"event_id": eid, "participant_id": pid, "role": "player"}
    assert 0 < await env.redis.ttl(gb.ticket_key(data["ticket"])) <= 30

    user_res = await _join(env, eid, env.user, "player")
    assert user_res.status_code == 200
    user_pid = user_res.json()["data"]["participant"]["id"]
    assert user_res.json()["data"]["participant"]["is_guest"] is False

    # first question goes out; re-joins keep the same participant and survival
    assert (await _admin(env, eid, "next")).status_code == 200
    again = (await _join(env, eid, guest)).json()["data"]
    assert again["participant"]["id"] == pid and again["participant"]["alive"] is True
    assert again["ticket"] != data["ticket"]
    # a first join after the first question = spectator, still a participant with 0 points
    late, _ = await _guest(env.redis, "늦은참가")
    late_data = (await _join(env, eid, late)).json()["data"]
    assert late_data["participant"]["alive"] is False
    assert late_data["event"]["participant_count"] == 3
    k = gb.GbKeys(eid)
    assert await env.redis.zscore(k.board, str(late_data["participant"]["id"])) == 0
    assert await env.redis.smembers(k.alive) == {str(pid), str(user_pid)}
    assert await env.redis.hget(k.nick, str(pid)) == "골든벨도전"

    async with get_session_factory()() as s:
        rows = (await s.scalars(select(GbParticipant).where(GbParticipant.event_id == eid))).all()
    assert len(rows) == 3
    assert {str(r.guest_id) for r in rows if r.guest_id} >= {guest_id}


async def test_concurrent_join_same_guest_is_one_participant(env: Env) -> None:
    event = await _create(env, ["choice"])
    await _admin(env, event["id"], "start")
    guest, _ = await _guest(env.redis)
    results = await asyncio.gather(*(_join(env, event["id"], guest) for _ in range(5)))
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["data"]["participant"]["id"] for r in results}) == 1


async def test_join_auth_rules(env: Env) -> None:
    event = await _create(env, ["choice"])
    eid = event["id"]
    await _admin(env, eid, "start")
    url = f"{API}/golden-bell/events/{eid}/join"
    _error(await env.client.post(url), 401, "AUTH_REQUIRED")
    _error(await _join(env, eid, "no-such-guest-token"), 401, "AUTH_REQUIRED")
    expired, _ = issue_access_token(env.user_id, ttl_sec=-60)
    _error(await _join(env, eid, expired), 401, "AUTH_TOKEN_EXPIRED")
    _error(await _join(env, eid, "a.b.c"), 401, "AUTH_REQUIRED")
    res = await env.client.post(url, headers={"Authorization": f"Basic {env.user}"})
    _error(res, 401, "AUTH_REQUIRED")
    # host tickets: admin only (non-admin user and guests -> 403)
    guest, _ = await _guest(env.redis)
    _error(await _join(env, eid, env.user, "host"), 403, "FORBIDDEN")
    _error(await _join(env, eid, guest, "host"), 403, "FORBIDDEN")
    host = await _join(env, eid, env.admin, "host")
    assert host.status_code == 200
    assert_contract(host.json(), "GbJoinResponse")
    assert host.json()["data"]["participant"] is None and host.json()["data"]["role"] == "host"
    raw = json.loads(await env.redis.get(gb.ticket_key(host.json()["data"]["ticket"])))
    assert raw == {"event_id": eid, "participant_id": None, "role": "host"}
    res = await env.client.post(url, json={"mode": "judge"}, headers=bearer(guest))
    _error(res, 400, "VALIDATION_FAILED")
    # a guest token is not accepted outside join/results (401, D45 M8)
    _error(
        await env.client.get(f"{API}/admin/golden-bell/events", headers=bearer(guest)),
        401,
        "AUTH_REQUIRED",
    )


async def test_join_rate_limit_per_subject(env: Env) -> None:
    event = await _create(env, ["choice"])
    await _admin(env, event["id"], "start")
    guest, guest_id = await _guest(env.redis)
    for _ in range(gb.JOIN_RATE_PER_MIN):
        assert (await _join(env, event["id"], guest)).status_code == 200
    res = await _join(env, event["id"], guest)
    _error(res, 429, "RATE_LIMITED")
    assert res.headers["Retry-After"]
    assert await env.redis.get(f"rl:gb_join:g:{guest_id}") == str(gb.JOIN_RATE_PER_MIN + 1)
    other, _ = await _guest(env.redis)  # another subject on the same IP is not limited
    assert (await _join(env, event["id"], other)).status_code == 200


# --- progression ----------------------------------------------------------------------------


async def _live_event(env: Env, names: list[str], players: int = 2) -> tuple[int, list[int]]:
    event = await _create(env, names)
    await _admin(env, event["id"], "start")
    pids = []
    for i in range(players):
        guest, _ = await _guest(env.redis, f"p{i}")
        pids.append((await _join(env, event["id"], guest)).json()["data"]["participant"]["id"])
    return event["id"], pids


async def test_next_reveal_flow_and_no_answer_leak(env: Env) -> None:
    eid, (p1, p2) = await _live_event(env, ["choice", "ox"])
    res = await _admin(env, eid, "next")
    assert res.status_code == 200, res.text
    live = res.json()["data"]
    assert live["phase"] == "question" and live["seq"] == 1 and live["deadline_at"]
    state = await gb.read_state(env.redis, eid)
    assert state is not None and state.choice_count == 3
    assert state.question == {
        "seq": 1,
        "kind": "choice",
        "body": "q1 본문",
        "choices": ["A", "B", "C"],
    }
    raw_state = await env.redis.hgetall(gb.GbKeys(eid).state)
    assert SECRET_EXPLANATION not in json.dumps(raw_state)
    assert raw_state["reveal"] == ""

    # reveal before the deadline: not_closed right away (no 3-second wait, D45 N3)
    started = time.monotonic()
    err = _error(await _admin(env, eid, "reveal"), 409, "INVALID_STATE", "not_closed")
    assert time.monotonic() - started < 1.0
    assert err["details"]["answer_grace_ms"] == 500 and err["details"]["deadline_at"]
    _error(await _admin(env, eid, "next"), 409, "INVALID_STATE", "wrong_phase")

    assert (await _answer(env.redis, eid, p1, 1, 1))[0] == "ack"  # correct ("B")
    assert (await _answer(env.redis, eid, p2, 1, 0))[0] == "ack"  # wrong
    await _close_question(env.redis, eid)
    await _grade_all(env.redis, eid)
    res = await _admin(env, eid, "reveal")
    assert res.status_code == 200, res.text
    assert_contract(res.json(), "GbLiveStateResponse")
    live = res.json()["data"]
    assert live["phase"] == "reveal" and live["alive"] == 1 and live["deadline_at"]
    reveal = (await gb.read_state(env.redis, eid)).reveal  # type: ignore[union-attr]
    assert reveal["answer"] == 1 and reveal["explanation"] == SECRET_EXPLANATION
    assert reveal["distribution"] == [1, 1, 0] and reveal["eliminated"] == 1
    assert await env.redis.hget(gb.GbKeys(eid).eliminated, str(p2)) == "1"
    _error(await _admin(env, eid, "reveal"), 409, "INVALID_STATE", "wrong_phase")

    assert (await _admin(env, eid, "next")).json()["data"]["seq"] == 2
    await _close_question(env.redis, eid)
    assert (await _admin(env, eid, "reveal")).status_code == 200  # nobody answered
    assert (await gb.read_state(env.redis, eid)).reveal["alive"] == 0  # type: ignore[union-attr]
    _error(await _admin(env, eid, "next"), 409, "INVALID_STATE", "wrong_phase")  # last question

    detail = await env.client.get(
        f"{API}/admin/golden-bell/events/{eid}", headers=bearer(env.admin)
    )
    assert_contract(detail.json(), "GbAdminEventResponse")
    assert detail.json()["data"]["live"]["phase"] == "reveal"


async def test_concurrent_next_reveal_end_only_one_wins(env: Env) -> None:
    eid, (p1, _p2) = await _live_event(env, ["choice", "ox"])
    results = await asyncio.gather(_admin(env, eid, "next"), _admin(env, eid, "next"))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (await gb.read_state(env.redis, eid)).seq == 1  # type: ignore[union-attr]
    await _answer(env.redis, eid, p1, 1, 1)
    await _close_question(env.redis, eid)
    await _grade_all(env.redis, eid)
    results = await asyncio.gather(_admin(env, eid, "reveal"), _admin(env, eid, "reveal"))
    assert sorted(r.status_code for r in results) == [200, 409]
    results = await asyncio.gather(_admin(env, eid, "end"), _admin(env, eid, "end"))
    assert sorted(r.status_code for r in results) == [200, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert loser.json()["error"]["details"]["reason"] == "not_live"
    ends = [f for _id, f in await env.redis.xrange(gb.GbKeys(eid).answers) if f["kind"] == "end"]
    assert len(ends) == 1


async def test_reveal_waits_for_grading_then_grading_pending(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gb, "REVEAL_WAIT_SEC", 0.4)
    eid, (p1, p2) = await _live_event(env, ["choice"])
    await _admin(env, eid, "next")
    await _answer(env.redis, eid, p1, 1, 1)
    await _answer(env.redis, eid, p2, 1, 1)
    await _close_question(env.redis, eid)
    started = time.monotonic()
    err = _error(await _admin(env, eid, "reveal"), 409, "INVALID_STATE", "grading_pending")
    assert err["details"]["pending"] == 2
    assert time.monotonic() - started >= 0.4
    assert (await gb.read_state(env.redis, eid)).phase == "question"  # type: ignore[union-attr]

    # grading finishes while reveal is polling -> reveal succeeds on the second decision
    async def grade_later() -> None:
        await asyncio.sleep(0.1)
        await _grade_all(env.redis, eid)

    monkeypatch.setattr(gb, "REVEAL_WAIT_SEC", 3.0)
    res, _ = await asyncio.gather(_admin(env, eid, "reveal"), grade_later())
    assert res.status_code == 200, res.text
    assert res.json()["data"]["alive"] == 2


async def test_failed_answer_does_not_block_reveal(env: Env) -> None:
    eid, (p1, p2) = await _live_event(env, ["choice"])
    await _admin(env, eid, "next")
    await _answer(env.redis, eid, p1, 1, 1)
    await _answer(env.redis, eid, p2, 1, 1)
    entries = await env.redis.xrange(gb.GbKeys(eid).answers)
    k = gb.GbKeys(eid)
    scripts = gb.GbScripts.register(env.redis)
    msg = gb.parse_answer_message(entries[0][1])
    await scripts.grade(
        keys=[k.graded(1), k.correct(1), k.board, k.answer_key],
        args=[msg.participant_id, 1, msg.answer, msg.latency_ms],
    )
    other = gb.parse_answer_message(entries[1][1])
    await scripts.fail(keys=[k.graded(1), k.failed(1)], args=[other.participant_id])  # Worker DLQ
    await _close_question(env.redis, eid)
    res = await _admin(env, eid, "reveal")
    assert res.status_code == 200, res.text
    state = await gb.read_state(env.redis, eid)
    assert state is not None and state.lost == 1 and state.reveal["eliminated"] == 1  # type: ignore[index]


async def test_end_during_question_and_rejoin_after_end(env: Env) -> None:
    eid, (p1, _p2) = await _live_event(env, ["choice", "ox"])
    await _admin(env, eid, "next")
    await _answer(env.redis, eid, p1, 1, 1)
    res = await _admin(env, eid, "end")
    assert res.status_code == 200, res.text
    live = res.json()["data"]
    assert live["status"] == "ended" and live["phase"] == "ended" and live["deadline_at"] is None
    assert live["alive"] == 2  # nobody eliminated by an unrevealed question
    stream = await env.redis.xrange(gb.GbKeys(eid).answers)
    assert [f["kind"] for _id, f in stream] == ["answer", "end"]
    _error(await _admin(env, eid, "end"), 409, "INVALID_STATE", "not_live")
    _error(await _join(env, eid, env.user), 409, "INVALID_STATE", "not_live")
    assert (await _answer(env.redis, eid, p1, 1, 0))[0] == "rejected"


async def test_end_from_waiting_with_zero_participants(env: Env) -> None:
    event = await _create(env, ["choice"])
    await _admin(env, event["id"], "start")
    res = await _admin(env, event["id"], "end")
    assert res.status_code == 200
    assert res.json()["data"]["participant_count"] == 0


# --- results --------------------------------------------------------------------------------


async def _finalize(eid: int, rows: dict[int, tuple[int, int, int, int | None]]) -> None:
    """What the Worker's final transaction writes (score, latency, rank, eliminated_at)."""
    async with get_session_factory()() as s:
        for pid, (score, latency, rank, elim) in rows.items():
            await s.execute(
                update(GbParticipant)
                .where(GbParticipant.id == pid)
                .values(
                    final_score=score,
                    total_latency_ms=latency,
                    final_rank=rank,
                    eliminated_at_seq=elim,
                )
            )
        await s.execute(
            update(GbEvent)
            .where(GbEvent.id == eid)
            .values(status="ended", finalized_at=datetime.now(UTC))
        )
        await s.commit()


async def test_results_not_finalized_then_rankings_and_me(env: Env) -> None:
    event = await _create(env, ["choice"])
    eid = event["id"]
    url = f"{API}/golden-bell/events/{eid}/results"
    err = _error(await env.client.get(url), 409, "INVALID_STATE", "not_finalized")
    assert err["details"]["status"] == "scheduled"
    await _admin(env, eid, "start")
    guests = [await _guest(env.redis, f"g{i}") for i in range(4)]
    pids = [(await _join(env, eid, g)).json()["data"]["participant"]["id"] for g, _ in guests]
    await _admin(env, eid, "end")
    _error(await env.client.get(url), 409, "INVALID_STATE", "not_finalized")  # ended, not final

    await _finalize(
        eid,
        {
            pids[0]: (1, 900, 1, None),
            pids[1]: (1, 1200, 2, None),
            pids[2]: (1, 1200, 2, None),
            pids[3]: (0, 0, 4, 1),
        },
    )
    res = await env.client.get(url, params={"limit": 3}, headers=bearer(guests[3][0]))
    assert res.status_code == 200, res.text
    assert_contract(res.json(), "GbResultsResponse")
    data = res.json()["data"]
    assert [r["rank"] for r in data["rankings"]] == [1, 2, 2]
    assert data["participant_count"] == 4 and data["question_count"] == 1
    assert data["me"] == {
        "participant_id": pids[3],
        "rank": 4,
        "score": 0,
        "total_latency_ms": 0,
        "eliminated_at_seq": 1,
    }
    rest = await env.client.get(url, params={"cursor": res.json()["meta"]["next_cursor"]})
    assert [r["participant_id"] for r in rest.json()["data"]["rankings"]] == [pids[3]]
    assert rest.json()["data"]["me"] is None and rest.json()["meta"]["next_cursor"] is None

    # expired / unknown guest token = anonymous (200, me null); a bad JWT stays 401 (M8)
    anon = await env.client.get(url, headers=bearer("expired-guest-token"))
    assert anon.status_code == 200 and anon.json()["data"]["me"] is None
    expired, _ = issue_access_token(env.user_id, ttl_sec=-60)
    _error(await env.client.get(url, headers=bearer(expired)), 401, "AUTH_TOKEN_EXPIRED")
    mine = await env.client.get(url, headers=bearer(env.user))
    assert mine.json()["data"]["me"] is None  # logged in but not a participant


async def test_results_of_finalized_event_without_participants(env: Env) -> None:
    event = await _create(env, ["choice"])
    await _admin(env, event["id"], "start")
    await _admin(env, event["id"], "end")
    await _finalize(event["id"], {})
    res = await env.client.get(f"{API}/golden-bell/events/{event['id']}/results")
    assert res.status_code == 200
    assert res.json()["data"]["rankings"] == [] and res.json()["data"]["participant_count"] == 0


async def test_join_scheduled_and_ended_are_not_live(env: Env) -> None:
    event = await _create(
        env, ["choice"], scheduled_at=(datetime.now(UTC) + timedelta(days=1)).isoformat()
    )
    res = await _join(env, event["id"], env.user)
    assert _error(res, 409, "INVALID_STATE", "not_live")["details"]["status"] == "scheduled"
