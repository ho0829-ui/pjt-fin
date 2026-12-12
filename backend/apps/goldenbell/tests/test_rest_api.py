from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest import mock

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.common.redis import get_redis
from apps.common.time import utc_now
from apps.goldenbell import question_source as question_source_mod
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.models import GbEventStatus
from apps.goldenbell.question_source import DjangoQuizzesQuestionSource, InMemoryQuestionSource
from apps.goldenbell.tests.conftest import sample_snapshots

VALID_PW = "CampusPass123"


def _without_quizzes_question(real_get_model: Callable[..., Any]) -> Callable[..., Any]:
    def _wrapped(
        app_label: str,
        model_name: str | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if app_label == "quizzes" and (model_name or "").lower() == "question":
            raise LookupError("quizzes.Question not installed")
        return real_get_model(app_label, model_name, *args, **kwargs)

    return _wrapped


def _auth(user: User) -> dict[str, str]:
    tok, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {tok}"}


@pytest.mark.django_db
def test_public_events_list_ordering_and_detail_join_url(api_client: APIClient) -> None:
    now = utc_now()
    later = services.create_demo_event(
        questions_count=2,
        title="나중 예정",
        scheduled_at=now + timedelta(hours=2),
    )
    sooner = services.create_demo_event(
        questions_count=2,
        title="먼저 예정",
        scheduled_at=now + timedelta(hours=1),
    )
    live_ev = services.create_demo_event(
        questions_count=2,
        title="진행중",
        scheduled_at=now + timedelta(hours=3),
    )
    services.start_event(live_ev.id)

    ended_ev = services.create_demo_event(questions_count=2, title="종료됨", scheduled_at=now)
    ended_ev.status = GbEventStatus.ENDED
    ended_ev.save(update_fields=["status", "updated_at"])

    res = api_client.get("/api/v1/golden-bell/events")
    assert res.status_code == 200
    ids = [e["id"] for e in res.json()["data"]["events"]]
    assert ids == [live_ev.id, sooner.id, later.id]

    detail = api_client.get(f"/api/v1/golden-bell/events/{ended_ev.id}")
    assert detail.status_code == 200
    d = detail.json()["data"]
    assert d["status"] == "ended"
    assert d["join_url"].endswith(f"/golden-bell/{ended_ev.id}")

    assert api_client.get("/api/v1/golden-bell/events/999999").status_code == 404


@pytest.mark.django_db
def test_join_idempotency_survivor_spectator_host_permissions_and_rate_limit(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = User.objects.create_user(
        email="gbadmin@example.com",
        password=VALID_PW,
        nickname="gbadmin",
        role=UserRole.ADMIN,
    )
    member = User.objects.create_user(
        email="gbuser@example.com",
        password=VALID_PW,
        nickname="gbuser",
    )
    ev = services.create_demo_event(questions_count=2, time_limit_sec=10, title="참가 테스트")

    # Join before start -> 409 not_live
    r_pre = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "player"},
        format="json",
        **_auth(member),
    )
    assert r_pre.status_code == 409
    assert r_pre.json()["error"]["code"] == "INVALID_STATE"
    assert r_pre.json()["error"]["details"]["reason"] == "not_live"

    services.start_event(ev.id)

    # First join during waiting -> alive=True; second join is idempotent with same participant.id
    r1 = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "player"},
        format="json",
        **_auth(member),
    )
    assert r1.status_code == 200
    j1 = r1.json()["data"]
    assert j1["participant"]["alive"] is True
    assert j1["participant"]["is_guest"] is False
    assert j1["ws_path"].startswith(f"/ws/golden-bell/{ev.id}/?ticket=")

    r2 = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "player"},
        format="json",
        **_auth(member),
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["participant"]["id"] == j1["participant"]["id"]
    assert r2.json()["data"]["ticket"] != j1["ticket"]

    # Non-admin user and guest cannot join as host -> 403
    r_host_user = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "host"},
        format="json",
        **_auth(member),
    )
    assert r_host_user.status_code == 403

    guest_res = api_client.post("/api/v1/auth/guest", {"nickname": "게스트참가"}, format="json")
    guest_tok = guest_res.json()["data"]["guest_token"]
    r_host_guest = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "host"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {guest_tok}",
    )
    assert r_host_guest.status_code == 403

    # Admin host join -> 200 role=host, participant=None
    r_host_ok = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "host"},
        format="json",
        **_auth(admin),
    )
    assert r_host_ok.status_code == 200
    assert r_host_ok.json()["data"]["role"] == "host"
    assert r_host_ok.json()["data"]["participant"] is None

    # Advance to question 1 -> new guest joiner becomes spectator (alive=False)
    services.next_question(ev.id)
    r_spec = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {"mode": "player"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {guest_tok}",
    )
    assert r_spec.status_code == 200
    assert r_spec.json()["data"]["participant"]["alive"] is False
    assert r_spec.json()["data"]["participant"]["is_guest"] is True

    # Per-principal rate limit (30/min -> monkeypatch to 2 for fast test)
    monkeypatch.setattr(gb, "JOIN_RATE_PER_MIN", 2)
    other_guest = api_client.post("/api/v1/auth/guest", {"nickname": "한도게스트"}, format="json")
    g2_tok = other_guest.json()["data"]["guest_token"]
    for _ in range(2):
        ok = api_client.post(
            f"/api/v1/golden-bell/events/{ev.id}/join",
            {},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {g2_tok}",
        )
        assert ok.status_code == 200
    limited = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {g2_tok}",
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"


@pytest.mark.django_db
def test_results_not_finalized_pagination_me_and_zero_participants(
    api_client: APIClient,
) -> None:
    # 0-participant event finalizes cleanly
    empty_ev = services.create_demo_event(questions_count=1, title="무참가자")
    services.start_event(empty_ev.id)
    assert api_client.get(f"/api/v1/golden-bell/events/{empty_ev.id}/results").status_code == 409
    services.end_event(empty_ev.id)
    services.finalize_event(empty_ev.id)
    r_empty = api_client.get(f"/api/v1/golden-bell/events/{empty_ev.id}/results")
    assert r_empty.status_code == 200
    assert r_empty.json()["data"]["rankings"] == []
    assert r_empty.json()["data"]["me"] is None

    # Multi-participant results with cursor pagination + user/guest/expired-guest me
    ev = services.create_demo_event(questions_count=1, title="결과 페이지네이션")
    services.start_event(ev.id)

    u1 = User.objects.create_user(email="r1@example.com", password=VALID_PW, nickname="rank1")
    u2 = User.objects.create_user(email="r2@example.com", password=VALID_PW, nickname="rank2")
    g_res = api_client.post("/api/v1/auth/guest", {"nickname": "rankguest"}, format="json")
    g_tok = g_res.json()["data"]["guest_token"]

    j1 = api_client.post(f"/api/v1/golden-bell/events/{ev.id}/join", {}, format="json", **_auth(u1))
    j2 = api_client.post(f"/api/v1/golden-bell/events/{ev.id}/join", {}, format="json", **_auth(u2))
    jg = api_client.post(
        f"/api/v1/golden-bell/events/{ev.id}/join",
        {},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {g_tok}",
    )
    p1 = j1.json()["data"]["participant"]["id"]
    p2 = j2.json()["data"]["participant"]["id"]
    pg = jg.json()["data"]["participant"]["id"]

    # Give p1 highest score, p2 & pg tied at 0
    get_redis().zadd(gb.GbKeys(ev.id).board, {str(p1): gb.board_points(300)})
    services.end_event(ev.id)
    services.finalize_event(ev.id)

    # Cursor pagination with limit=2 -> page 1 (2 items) + page 2 (1 item)
    page1 = api_client.get(f"/api/v1/golden-bell/events/{ev.id}/results?limit=2", **_auth(u1))
    assert page1.status_code == 200
    b1 = page1.json()
    assert len(b1["data"]["rankings"]) == 2
    assert b1["data"]["me"]["participant_id"] == p1
    assert b1["data"]["me"]["rank"] == 1
    assert b1["data"]["me"]["score"] == 1
    cursor = b1["meta"]["next_cursor"]
    assert cursor is not None

    page2 = api_client.get(
        f"/api/v1/golden-bell/events/{ev.id}/results?limit=2&cursor={cursor}",
        HTTP_AUTHORIZATION=f"Bearer {g_tok}",
    )
    assert page2.status_code == 200
    b2 = page2.json()
    assert len(b2["data"]["rankings"]) == 1
    assert b2["meta"]["next_cursor"] is None
    assert b2["data"]["me"]["participant_id"] == pg
    assert b2["data"]["me"]["rank"] == 2
    all_pids = [r["participant_id"] for r in b1["data"]["rankings"] + b2["data"]["rankings"]]
    assert all_pids == [p1, p2, pg]

    # Expired guest token -> 200 with me=None (04-api §0, L8)
    exp_guest = api_client.get(
        f"/api/v1/golden-bell/events/{ev.id}/results",
        HTTP_AUTHORIZATION="Bearer expirednonexistentguesttoken",
    )
    assert exp_guest.status_code == 200
    assert exp_guest.json()["data"]["me"] is None

    # Invalid cursor -> 400 VALIDATION_FAILED
    bad_cur = api_client.get(f"/api/v1/golden-bell/events/{ev.id}/results?cursor=!!!bad!!!")
    assert bad_cur.status_code == 400
    assert bad_cur.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_admin_auth_question_source_503_and_in_memory_source_crud(api_client: APIClient) -> None:
    admin = User.objects.create_user(
        email="admgb@example.com",
        password=VALID_PW,
        nickname="admgb",
        role=UserRole.ADMIN,
    )
    normal = User.objects.create_user(
        email="normgb@example.com",
        password=VALID_PW,
        nickname="normgb",
    )
    sched = (utc_now() + timedelta(hours=1)).isoformat()

    # Unauthenticated -> 401; non-admin -> 403
    assert api_client.get("/api/v1/admin/golden-bell/events").status_code == 401
    assert api_client.get("/api/v1/admin/golden-bell/events", **_auth(normal)).status_code == 403

    # Default DjangoQuizzesQuestionSource returns 503 while quizzes.Question is absent (D59, D62)
    real_get_model = question_source_mod.django_apps.get_model
    with mock.patch.object(
        question_source_mod.django_apps,
        "get_model",
        side_effect=_without_quizzes_question(real_get_model),
    ):
        r_pool_503 = api_client.get("/api/v1/admin/golden-bell/questions", **_auth(admin))
        assert r_pool_503.status_code == 503
        assert r_pool_503.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

        r_create_503 = api_client.post(
            "/api/v1/admin/golden-bell/events",
            {
                "title": "준비전",
                "scheduled_at": sched,
                "time_limit_sec": 15,
                "question_ids": [101],
            },
            format="json",
            **_auth(admin),
        )
        assert r_create_503.status_code == 503

    # With InMemoryQuestionSource: pool, validation boundaries, snapshot creation, admin detail
    InMemoryQuestionSource.configure(sample_snapshots())
    with override_settings(
        GOLDEN_BELL_QUESTION_SOURCE="apps.goldenbell.question_source.InMemoryQuestionSource"
    ):
        pool_all = api_client.get("/api/v1/admin/golden-bell/questions?limit=2", **_auth(admin))
        assert pool_all.status_code == 200
        assert [q["question_id"] for q in pool_all.json()["data"]["questions"]] == [101, 102]
        assert pool_all.json()["meta"]["next_cursor"] is not None

        pool_os = api_client.get(
            "/api/v1/admin/golden-bell/questions?building_slug=os", **_auth(admin)
        )
        assert [q["question_id"] for q in pool_os.json()["data"]["questions"]] == [101]

        # time_limit_sec out of 5..60 -> 400
        bad_tl = api_client.post(
            "/api/v1/admin/golden-bell/events",
            {"title": "짧음", "scheduled_at": sched, "time_limit_sec": 4, "question_ids": [101]},
            format="json",
            **_auth(admin),
        )
        assert bad_tl.status_code == 400

        # unverified (104) or non-golden-bell (105) -> 400 VALIDATION_FAILED
        bad_q = api_client.post(
            "/api/v1/admin/golden-bell/events",
            {
                "title": "미검증",
                "scheduled_at": sched,
                "time_limit_sec": 15,
                "question_ids": [101, 104],
            },
            format="json",
            **_auth(admin),
        )
        assert bad_q.status_code == 400
        assert "question_ids" in bad_q.json()["error"]["details"]

        # Valid create -> 201 with snapshot answers & explanation
        created = api_client.post(
            "/api/v1/admin/golden-bell/events",
            {
                "title": "정식 골든벨",
                "scheduled_at": sched,
                "time_limit_sec": 20,
                "question_ids": [101, 102, 103],
            },
            format="json",
            **_auth(admin),
        )
        assert created.status_code == 201
        ev_data = created.json()["data"]
        assert ev_data["question_count"] == 3
        assert len(ev_data["questions"]) == 3
        assert ev_data["questions"][0]["answer"] == 1
        assert ev_data["questions"][0]["explanation"] == "큐가 FIFO입니다."

        # Admin list & detail
        admin_list = api_client.get("/api/v1/admin/golden-bell/events", **_auth(admin))
        assert admin_list.status_code == 200
        assert admin_list.json()["data"]["events"][0]["id"] == ev_data["id"]

        admin_detail = api_client.get(
            f"/api/v1/admin/golden-bell/events/{ev_data['id']}", **_auth(admin)
        )
        assert admin_detail.status_code == 200
        assert admin_detail.json()["data"]["live"]["status"] == "scheduled"


@pytest.mark.django_db
def test_admin_question_source_test_stays_green_when_quizzes_question_exists(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D62 (M2): existing 503 test still passes even after B introduces quizzes.Question."""
    fake_question_model = mock.MagicMock(name="FakeQuizzesQuestion")
    real_get_model = question_source_mod.django_apps.get_model

    def _with_fake_quizzes_question(
        app_label: str,
        model_name: str | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if app_label == "quizzes" and (model_name or "").lower() == "question":
            return fake_question_model
        return real_get_model(app_label, model_name, *args, **kwargs)

    monkeypatch.setattr(
        question_source_mod.django_apps,
        "get_model",
        _with_fake_quizzes_question,
    )
    # Confirm quizzes.Question resolves to the simulated model before running the existing test.
    assert DjangoQuizzesQuestionSource()._get_question_model() is fake_question_model

    test_admin_auth_question_source_503_and_in_memory_source_crud(api_client)
