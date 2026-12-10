"""A3 콘텐츠 동기화 관리: GET·POST /admin/content/sync (admin, Redis 값 정규화)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import pytest
from tests._fixtures import DbClient
from tests.test_control_room_support import (
    API,
    CtrlEnv,
    add_user,
    assert_matches_openapi,
    bearer,
    ctrl_env,
)

from app.services.content_admin import parse_last_result

SYNC = f"{API}/admin/content/sync"
LAST = "content:sync:last"
STREAM = "events:content"
DLQ = "dlq:events:content"


@pytest.fixture
async def env(db_client: DbClient, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[CtrlEnv]:
    async with ctrl_env(db_client, monkeypatch) as value:
        yield value


@pytest.fixture
async def admin(env: CtrlEnv) -> dict[str, str]:
    return bearer(await add_user(env.session, role="admin"))


async def test_admin_only(env: CtrlEnv) -> None:
    for method in ("GET", "POST"):
        assert (await env.client.request(method, SYNC)).status_code == 401
        researcher = bearer(await add_user(env.session))
        res = await env.client.request(method, SYNC, headers=researcher)
        assert res.status_code == 403 and res.json()["error"]["code"] == "FORBIDDEN"
    assert await env.redis.exists(STREAM) == 0


async def test_status_when_nothing_ran_yet(env: CtrlEnv, admin: dict[str, str]) -> None:
    res = await env.client.get(SYNC, headers=admin)
    assert res.status_code == 200, res.text
    assert_matches_openapi(res.json(), "ContentSyncStatusResponse")
    assert res.json() == {"data": {"pending": 0, "last_result": None, "recent_failures": []}}


async def test_status_reads_backlog_last_result_and_failures(
    env: CtrlEnv, admin: dict[str, str]
) -> None:
    redis = env.redis
    await redis.xgroup_create(STREAM, "content-sync", id="0", mkstream=True)
    for _ in range(3):
        await redis.xadd(STREAM, {"type": "sync"})
    await redis.xreadgroup("content-sync", "w1", {STREAM: ">"}, count=1)  # pending 1, lag 2
    await redis.hset(
        LAST,
        mapping={
            "message_id": "1765420000000-0",
            "status": "ok",
            "finished_at": "2026-12-11T02:00:03.123456+00:00",
            "only": "",
            "force": "0",
            "requested_by": "",
            "total_changes": "3",
            "warnings": "1",
            "errors": "0",
        },
    )
    ids = []
    for i in range(12):
        ids.append(
            await redis.xadd(
                DLQ,
                {
                    "type": "sync",
                    "only": "os" if i % 2 else "",
                    "requested_by": "ci" if i % 2 else "",
                    "source_id": f"1765400000000-{i}",
                    "reason": f"invalid: errors={i}",
                    "failed_at": "2026-12-10T20:33:20+00:00",
                },
            )
        )
    no_meta = await redis.xadd(DLQ, {"type": "nope"})  # older entries may lack fields

    res = await env.client.get(SYNC, headers=admin)
    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "ContentSyncStatusResponse")
    data = body["data"]
    assert data["pending"] == 3
    last = data["last_result"]
    assert last["only"] is None and last["requested_by"] is None and last["force"] is False
    assert (last["total_changes"], last["warnings"], last["errors"]) == (3, 1, 0)
    assert last["status"] == "ok" and last["message_id"] == "1765420000000-0"

    failures = data["recent_failures"]
    assert len(failures) == 10
    newest = failures[0]
    assert newest["message_id"] == no_meta and newest["reason"] == ""
    assert newest["only"] is None and newest["requested_by"] is None
    stamp = int(no_meta.split("-")[0])
    assert abs(datetime.fromisoformat(newest["failed_at"]).timestamp() * 1000 - stamp) < 1000
    assert failures[1] == {
        "message_id": "1765400000000-11",
        "reason": "invalid: errors=11",
        "failed_at": "2026-12-10T20:33:20Z",
        "only": "os",
        "requested_by": "ci",
    }
    assert failures[2]["only"] is None and failures[2]["requested_by"] is None
    assert ids  # oldest two fell outside the 10


def test_last_result_encoding() -> None:
    base = {
        "message_id": "1-0",
        "status": "conflict",
        "finished_at": "2026-12-11T02:00:03+00:00",
        "only": "os",
        "force": "1",
        "requested_by": "admin",
        "total_changes": "0",
        "warnings": "0",
        "errors": "2",
    }
    parsed = parse_last_result(base)
    assert parsed is not None and parsed.force is True and parsed.only == "os"
    assert parse_last_result({**base, "force": "0"}).force is False  # type: ignore[union-attr]
    assert parse_last_result({}) is None
    for broken in (
        {"status": "retry"},
        {"errors": "x"},
        {"total_changes": "-1"},
        {"finished_at": ""},
        {"message_id": ""},
    ):
        assert parse_last_result({**base, **broken}) is None, broken


async def test_request_sync_without_body(env: CtrlEnv, admin: dict[str, str]) -> None:
    res = await env.client.post(SYNC, headers=admin)
    assert res.status_code == 202, res.text
    body = res.json()
    assert_matches_openapi(body, "ContentSyncAcceptedResponse")
    data = body["data"]
    assert data["only"] is None and data["force"] is False
    [(message_id, fields)] = await env.redis.xrange(STREAM)
    assert data["message_id"] == message_id
    assert fields == {"type": "sync", "force": "0", "requested_by": "admin"}


async def test_request_sync_with_options(env: CtrlEnv, admin: dict[str, str]) -> None:
    res = await env.client.post(SYNC, json={"only": "os", "force": True}, headers=admin)
    assert res.status_code == 202
    assert res.json()["data"]["only"] == "os" and res.json()["data"]["force"] is True
    [(_id, fields)] = await env.redis.xrange(STREAM)
    assert fields == {"type": "sync", "only": "os", "force": "1", "requested_by": "admin"}
    res = await env.client.post(SYNC, json={"only": None}, headers=admin)
    assert res.status_code == 202 and res.json()["data"]["only"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"only": "Bad Slug"},
        {"only": "../os"},
        {"only": "a" * 65},
        {"force": "yes"},
        {"force": 1},
        {"ref": "abc"},
    ],
)
async def test_request_sync_validation(
    env: CtrlEnv, admin: dict[str, str], body: dict[str, Any]
) -> None:
    res = await env.client.post(SYNC, json=body, headers=admin)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"
    assert await env.redis.exists(STREAM) == 0
