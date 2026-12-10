"""F-ADV 지도교수 조회 API: /advisor/assignments(·/{id}·/complete), /advisor/reviews/today."""

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import update
from tests._fixtures import DbClient
from tests.test_experiments import CPU_CONFIG, assert_matches_openapi

from app.security.tokens import issue_access_token
from app.services import advisor as advisor_service
from campus_common import get_settings
from campus_common.models import (
    AdvisorAssignment,
    Building,
    Concept,
    Experiment,
    ExperimentConcept,
    ExperimentType,
    Question,
    QuestionConcept,
    ReviewSchedule,
    User,
)

API = "/api/v1/advisor"
# 2026-12-12 00:30 KST (UTC 날짜는 아직 12-11): 오늘 0시 KST = 12-11T15:00Z, 내일 0시 = 12-12T15:00Z
NOW = datetime(2026, 12, 11, 15, 30, tzinfo=UTC)
TODAY0 = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
TOMORROW0 = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
SJF_CONFIG = {**CPU_CONFIG, "algorithm": "SJF"}


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def auth(user_id: int) -> dict[str, str]:
    token, _ = issue_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@dataclass
class Seed:
    alice: int
    bob: int
    unverified: int
    cpu: int
    draft: int
    hash: int
    c_cpu: int
    c_rr: int
    c_hash: int


def _experiment(slug: str, building_id: int, type_key: str, **kw: Any) -> Experiment:
    return Experiment(
        slug=slug,
        building_id=building_id,
        type_key=type_key,
        title=kw.pop("title", slug),
        config=kw.pop("config", CPU_CONFIG),
        difficulty=1,
        content_path=f"content/{slug}.md",
        content_hash=secrets.token_hex(32),
        status=kw.pop("status", "published"),
        **kw,
    )


def _question(experiment_id: int, key: str, **kw: Any) -> Question:
    return Question(
        experiment_id=experiment_id,
        key=key,
        kind=kw.pop("kind", "predict"),
        body=kw.pop("body", f"{key} 본문"),
        choices=kw.pop("choices", ["RR", "SJF"]),
        answer="SJF",
        hints=["h1", "h2", "h3"],
        explanation="SECRET-EXPLANATION",
        source=kw.pop("source", "content"),
        verified=kw.pop("verified", True),
        **kw,
    )


async def _seed(db: DbClient) -> Seed:
    s = db.session
    os_b = Building(
        slug="os", kind="lab", name="운영체제", status="open", map_slot="lab-1", color="#4F7DF3"
    )
    ds_b = Building(
        slug="ds", kind="lab", name="자료구조", status="open", map_slot="lab-4", color="#22AA66"
    )
    s.add_all(
        [
            os_b,
            ds_b,
            ExperimentType(key="cpu_scheduler", name="CPU 스케줄러", config_schema={}),
            ExperimentType(key="hash_table", name="해시 테이블", config_schema={}),
        ]
    )
    alice = User(email="alice@example.com", nickname="alice", email_verified_at=NOW)
    bob = User(email="bob@example.com", nickname="bob", email_verified_at=NOW)
    unverified = User(email="new@example.com", nickname="new")
    s.add_all([alice, bob, unverified])
    await s.flush()
    cpu = _experiment(
        "cpu-scheduling", os_b.id, "cpu_scheduler", title="CPU 스케줄링", sort_order=1
    )
    cpu2 = _experiment("cpu-advanced", os_b.id, "cpu_scheduler", sort_order=2)
    cpu3 = _experiment("cpu-third", os_b.id, "cpu_scheduler", sort_order=3)
    cpu4 = _experiment("cpu-fourth", os_b.id, "cpu_scheduler", sort_order=4)
    draft = _experiment("cpu-draft", os_b.id, "cpu_scheduler", status="draft", sort_order=0)
    hash_exp = _experiment(
        "hash-table", ds_b.id, "hash_table", config={"capacity": 8}, title="해시 테이블"
    )
    c_cpu = Concept(slug="cpu-scheduling", name="CPU 스케줄링", building_id=os_b.id)
    c_rr = Concept(slug="round-robin", name="라운드 로빈", building_id=os_b.id)
    c_hash = Concept(slug="hashing", name="해싱", building_id=ds_b.id)
    s.add_all([cpu, cpu2, cpu3, cpu4, draft, hash_exp, c_cpu, c_rr, c_hash])
    await s.flush()
    # c_cpu: 공개 실험 4개(+draft) → 최대 3개, sort_order 순. c_rr: cpu만
    s.add_all(
        [
            ExperimentConcept(experiment_id=e.id, concept_id=c_cpu.id)
            for e in (cpu4, cpu3, cpu2, cpu, draft)
        ]
        + [
            ExperimentConcept(experiment_id=cpu.id, concept_id=c_rr.id),
            ExperimentConcept(experiment_id=hash_exp.id, concept_id=c_hash.id),
        ]
    )
    questions = [
        _question(cpu.id, "q1", misconception="sjf-always-optimal"),
        _question(cpu.id, "q2", kind="ox", choices=None),
        _question(cpu.id, "q3"),
        _question(cpu.id, "q4"),
        _question(cpu.id, "q5"),
        _question(cpu.id, "q6"),
        _question(cpu.id, "ai1", source="ai", misconception="sjf-always-optimal"),
        _question(cpu.id, "ai-unverified", source="ai", verified=False),
        _question(cpu.id, "unverified", verified=False, misconception="sjf-always-optimal"),
        _question(draft.id, "dq1"),
        _question(hash_exp.id, "h1", misconception="hash-collision"),
    ]
    s.add_all(questions)
    await s.flush()
    by_key = {q.key: q for q in questions}
    # c_cpu 문제: q1~q4 (최대 3개), 미검수·draft·AI 문제는 제외
    s.add_all(
        [
            QuestionConcept(question_id=by_key[k].id, concept_id=c_cpu.id)
            for k in ("unverified", "dq1", "ai1", "q4", "q3", "q2", "q1")
        ]
        + [QuestionConcept(question_id=by_key["h1"].id, concept_id=c_hash.id)]
    )
    await s.commit()
    return Seed(
        alice=alice.id,
        bob=bob.id,
        unverified=unverified.id,
        cpu=cpu.id,
        draft=draft.id,
        hash=hash_exp.id,
        c_cpu=c_cpu.id,
        c_rr=c_rr.id,
        c_hash=c_hash.id,
    )


async def _assign(
    db: DbClient, user_id: int, experiment_id: int, created_at: datetime, **kw: Any
) -> int:
    row = AdvisorAssignment(
        user_id=user_id,
        experiment_id=experiment_id,
        kind=kw.pop("kind", "misconception_lab"),
        simulator_config=kw.pop("simulator_config", SJF_CONFIG),
        misconception_id=kw.pop("misconception_id", "sjf-always-optimal"),
        misconception=kw.pop("misconception", "SJF는 항상 평균 대기 시간이 가장 짧다"),
        reason=kw.pop("reason", "q1에서 SJF를 골랐어요."),
        status=kw.pop("status", "assigned"),
        due_at=kw.pop("due_at", created_at + timedelta(days=3)),
        created_at=created_at,
        updated_at=created_at,
    )
    db.session.add(row)
    await db.session.commit()
    return row.id


# ---------------------------------------------------------------- 목록


async def test_list_requires_login(db_client: DbClient) -> None:
    res = await db_client.client.get(f"{API}/assignments")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"


async def test_list_unverified_user_gets_empty_200(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    await _assign(db_client, seed.alice, seed.cpu, NOW)
    res = await db_client.client.get(f"{API}/assignments", headers=auth(seed.unverified))
    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "AdvisorAssignmentListResponse")
    assert body == {"data": {"assignments": []}, "meta": {"next_cursor": None}}


async def test_list_newest_first_with_cursor_and_status(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    base = NOW - timedelta(days=5)
    ids = [
        await _assign(db_client, seed.alice, seed.cpu, base),
        await _assign(db_client, seed.alice, seed.hash, base + timedelta(hours=1), status="done"),
        # 같은 created_at 두 개: id 내림차순으로 끊김 없이
        await _assign(db_client, seed.alice, seed.cpu, base + timedelta(hours=2)),
        await _assign(db_client, seed.alice, seed.cpu, base + timedelta(hours=2), kind="review"),
        await _assign(db_client, seed.alice, seed.cpu, base + timedelta(hours=3)),
    ]
    await _assign(db_client, seed.bob, seed.cpu, base + timedelta(hours=4))  # 남의 과제

    seen: list[int] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        res = await db_client.client.get(
            f"{API}/assignments", params=params, headers=auth(seed.alice)
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert_matches_openapi(body, "AdvisorAssignmentListResponse")
        seen += [a["id"] for a in body["data"]["assignments"]]
        pages += 1
        cursor = body["meta"]["next_cursor"]
        if cursor is None:
            break
    assert seen == [ids[4], ids[3], ids[2], ids[1], ids[0]]
    assert pages == 3

    first = (await db_client.client.get(f"{API}/assignments", headers=auth(seed.alice))).json()[
        "data"
    ]["assignments"][0]
    assert first["experiment_slug"] == "cpu-scheduling"
    assert first["building_slug"] == "os"
    assert first["type_key"] == "cpu_scheduler"
    assert "simulator_config" not in first

    res = await db_client.client.get(
        f"{API}/assignments", params={"status": "done"}, headers=auth(seed.alice)
    )
    assert [a["id"] for a in res.json()["data"]["assignments"]] == [ids[1]]
    assert res.json()["data"]["assignments"][0]["building_slug"] == "ds"


@pytest.mark.parametrize(
    "params",
    [
        {"cursor": "not-a-cursor"},
        {"cursor": "e30"},  # {}
        {"cursor": "eyJjcmVhdGVkX2F0IjoiMjAyNi0xMi0xMFQwMzoyMDowMCIsImlkIjoxfQ"},  # tz 없음
        {"cursor": ""},
        {"limit": 0},
        {"limit": 101},
        {"status": "deleted"},
    ],
)
async def test_list_rejects_bad_query(db_client: DbClient, params: dict[str, Any]) -> None:
    seed = await _seed(db_client)
    res = await db_client.client.get(f"{API}/assignments", params=params, headers=auth(seed.alice))
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


def test_cursor_round_trip() -> None:
    at = datetime(2026, 12, 10, 3, 20, tzinfo=UTC)
    cursor = advisor_service.encode_cursor(at, 5000)
    assert "=" not in cursor
    decoded = advisor_service.decode_cursor(cursor)
    assert (decoded.created_at, decoded.id) == (at, 5000)
    # core.yaml 예시 커서도 읽는다
    example = advisor_service.decode_cursor(
        "eyJjcmVhdGVkX2F0IjoiMjAyNi0xMi0xMFQwMzoyMDowMFoiLCJpZCI6NTAwMH0"
    )
    assert (example.created_at, example.id) == (at, 5000)


# ---------------------------------------------------------------- 상세


async def test_detail_returns_config_and_verified_questions(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.alice, seed.cpu, NOW)
    res = await db_client.client.get(f"{API}/assignments/{aid}", headers=auth(seed.alice))
    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "AdvisorAssignmentDetailResponse")
    data = body["data"]
    assert data["simulator_config"] == SJF_CONFIG
    assert data["misconception_id"] == "sjf-always-optimal"
    # 같은 오개념의 검수된 문제(콘텐츠·AI)만. 미검수는 빠진다
    assert [q["key"] for q in data["questions"]] == ["q1", "ai1"]
    for q in data["questions"]:
        assert set(q) == {"id", "key", "kind", "body", "choices"}
    assert "SECRET" not in res.text


async def test_detail_falls_back_to_content_questions(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.alice, seed.cpu, NOW, kind="review", misconception_id=None)
    res = await db_client.client.get(f"{API}/assignments/{aid}", headers=auth(seed.alice))
    data = res.json()["data"]
    assert data["misconception_id"] is None
    # 콘텐츠 문제 최대 5개, id 순 (AI·미검수 제외)
    assert [q["key"] for q in data["questions"]] == ["q1", "q2", "q3", "q4", "q5"]


async def test_detail_draft_experiment_has_no_questions(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.alice, seed.draft, NOW, misconception_id=None)
    res = await db_client.client.get(f"{API}/assignments/{aid}", headers=auth(seed.alice))
    assert res.status_code == 200
    assert res.json()["data"]["questions"] == []


async def test_detail_404_for_other_users_or_missing(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.bob, seed.cpu, NOW)
    for path in (f"{API}/assignments/{aid}", f"{API}/assignments/{aid + 1000}"):
        res = await db_client.client.get(path, headers=auth(seed.alice))
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "NOT_FOUND"
    res = await db_client.client.get(f"{API}/assignments/0", headers=auth(seed.alice))
    assert res.status_code == 400


# ---------------------------------------------------------------- 완료


async def test_complete_is_idempotent(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.alice, seed.cpu, NOW - timedelta(days=1))
    url = f"{API}/assignments/{aid}/complete"

    first = await db_client.client.post(url, headers=auth(seed.alice))
    assert first.status_code == 200
    assert_matches_openapi(first.json(), "AdvisorAssignmentResponse")
    data = first.json()["data"]
    assert data["status"] == "done"
    assert data["updated_at"] != data["created_at"]

    again = await db_client.client.post(url, headers=auth(seed.alice))
    assert again.status_code == 200
    assert again.json()["data"] == data  # 바뀐 것 없음 (updated_at 그대로)


async def test_complete_expired_counts_as_done(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.alice, seed.cpu, NOW - timedelta(days=5), status="expired")
    res = await db_client.client.post(f"{API}/assignments/{aid}/complete", headers=auth(seed.alice))
    assert res.status_code == 200
    assert res.json()["data"]["status"] == "done"
    listed = await db_client.client.get(
        f"{API}/assignments", params={"status": "done"}, headers=auth(seed.alice)
    )
    assert [a["id"] for a in listed.json()["data"]["assignments"]] == [aid]


async def test_complete_404_for_other_users(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    aid = await _assign(db_client, seed.bob, seed.cpu, NOW)
    res = await db_client.client.post(f"{API}/assignments/{aid}/complete", headers=auth(seed.alice))
    assert res.status_code == 404
    await db_client.session.rollback()
    row = await db_client.session.get(AdvisorAssignment, aid, populate_existing=True)
    assert row is not None and row.status == "assigned"


# ---------------------------------------------------------------- 오늘의 복습


async def _schedule(db: DbClient, user_id: int, concept_id: int, at: datetime) -> None:
    db.session.add(
        ReviewSchedule(
            user_id=user_id, concept_id=concept_id, next_review_at=at, interval_days=2, streak=1
        )
    )
    await db.session.commit()


async def test_today_reviews_uses_kst_boundary(
    db_client: DbClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(advisor_service, "utc_now", lambda: NOW)
    seed = await _seed(db_client)
    await _schedule(db_client, seed.alice, seed.c_rr, TODAY0 - timedelta(seconds=1))  # 어제
    await _schedule(db_client, seed.alice, seed.c_cpu, TODAY0)  # 오늘 0시 KST
    await _schedule(db_client, seed.alice, seed.c_hash, TOMORROW0)  # 내일 0시 KST → 제외
    await _schedule(db_client, seed.bob, seed.c_rr, TODAY0)  # 남의 일정

    res = await db_client.client.get(f"{API}/reviews/today", headers=auth(seed.alice))
    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "TodayReviewsResponse")
    data = body["data"]
    assert data["service_date"] == "2026-12-12"  # UTC 날짜(12-11)가 아니라 KST
    assert data["total"] == 2
    rr, cpu = data["reviews"]
    assert (rr["concept_slug"], rr["overdue"]) == ("round-robin", True)
    assert (cpu["concept_slug"], cpu["overdue"]) == ("cpu-scheduling", False)
    assert rr["building_slug"] == "os"
    assert [e["slug"] for e in rr["experiments"]] == ["cpu-scheduling"]
    assert rr["questions"] == []
    # 공개 실험 최대 3개(sort_order 순, draft 제외), 검수된 공개 콘텐츠 문제 최대 3개
    assert [e["slug"] for e in cpu["experiments"]] == [
        "cpu-scheduling",
        "cpu-advanced",
        "cpu-third",
    ]
    assert [q["key"] for q in cpu["questions"]] == ["q1", "q2", "q3"]
    assert "SECRET" not in res.text

    # 한 시간 전(12-11 23:30 KST)에는 오늘이 12-11이라 0시 KST 일정은 아직 아니다
    monkeypatch.setattr(advisor_service, "utc_now", lambda: NOW - timedelta(hours=1))
    earlier = (await db_client.client.get(f"{API}/reviews/today", headers=auth(seed.alice))).json()[
        "data"
    ]
    assert earlier["service_date"] == "2026-12-11"
    assert [r["concept_slug"] for r in earlier["reviews"]] == ["round-robin"]
    assert earlier["reviews"][0]["overdue"] is False


async def test_today_reviews_caps_at_100_with_total(
    db_client: DbClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(advisor_service, "utc_now", lambda: NOW)
    seed = await _seed(db_client)
    building = await db_client.session.get(Building, 1)
    assert building is not None
    concepts = [
        Concept(slug=f"bulk-{i}", name=f"개념 {i}", building_id=building.id) for i in range(101)
    ]
    db_client.session.add_all(concepts)
    await db_client.session.flush()
    db_client.session.add_all(
        ReviewSchedule(
            user_id=seed.alice,
            concept_id=c.id,
            next_review_at=TODAY0 + timedelta(minutes=i),
        )
        for i, c in enumerate(concepts)
    )
    await db_client.session.commit()

    data = (await db_client.client.get(f"{API}/reviews/today", headers=auth(seed.alice))).json()[
        "data"
    ]
    assert data["total"] == 101
    assert len(data["reviews"]) == 100
    assert data["reviews"][0]["concept_slug"] == "bulk-0"


async def test_today_reviews_unverified_user_gets_empty_200(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    res = await db_client.client.get(f"{API}/reviews/today", headers=auth(seed.unverified))
    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "TodayReviewsResponse")
    assert body["data"]["total"] == 0
    assert body["data"]["reviews"] == []


async def test_today_reviews_requires_login(db_client: DbClient) -> None:
    res = await db_client.client.get(f"{API}/reviews/today")
    assert res.status_code == 401


async def test_withdrawn_user_cannot_read(db_client: DbClient) -> None:
    seed = await _seed(db_client)
    await db_client.session.execute(
        update(User).where(User.id == seed.alice).values(deleted_at=NOW)
    )
    await db_client.session.commit()
    res = await db_client.client.get(f"{API}/assignments", headers=auth(seed.alice))
    assert res.status_code == 401
