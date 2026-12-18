from __future__ import annotations

import json
import secrets

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Experiment,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import ExperimentProgress


def _auth_headers(user: User) -> dict[str, str]:
    token, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _seed_experiments() -> tuple[Experiment, Experiment]:
    building = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    cpu_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    pub = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=cpu_type,
        title="CPU 스케줄링 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    draft = Experiment.objects.create(
        slug="draft-exp",
        building=building,
        type=cpu_type,
        title="초안 실험",
        difficulty=1,
        status=ExperimentStatus.DRAFT,
    )
    return pub, draft


def _create_user(email: str = "prog@example.com", nickname: str = "progusr") -> User:
    return User.objects.create_user(
        email=email,
        password=secrets.token_urlsafe(12),
        nickname=nickname,
    )


@pytest.mark.django_db
def test_progress_requires_authentication_and_rejects_guest_token() -> None:
    _seed_experiments()
    client = APIClient()

    res_get = client.get("/api/v1/experiments/cpu-scheduling/progress")
    assert res_get.status_code == 401
    assert res_get.json()["error"]["code"] == "AUTH_REQUIRED"
    assert res_get["WWW-Authenticate"] == "Bearer"

    res_put = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress"},
        format="json",
    )
    assert res_put.status_code == 401
    assert res_put.json()["error"]["code"] == "AUTH_REQUIRED"

    # Dotless guest token is rejected with 401 AUTH_REQUIRED
    guest_token = secrets.token_hex(24)
    res_guest = client.get(
        "/api/v1/experiments/cpu-scheduling/progress",
        HTTP_AUTHORIZATION=f"Bearer {guest_token}",
    )
    assert res_guest.status_code == 401
    assert res_guest.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.django_db
def test_progress_get_default_put_upsert_non_regression_and_server_fields_ignored() -> None:
    exp, _ = _seed_experiments()
    user = _create_user()
    headers = _auth_headers(user)
    client = APIClient()

    # No record yet -> 200 not_started
    res_empty = client.get("/api/v1/experiments/cpu-scheduling/progress", **headers)
    assert res_empty.status_code == 200
    assert res_empty.json()["meta"] == {}
    assert res_empty.json()["data"] == {
        "experiment_id": exp.id,
        "experiment_slug": "cpu-scheduling",
        "status": "not_started",
        "best_score": None,
        "attempts": 0,
        "last_state": None,
        "last_visited_at": None,
        "updated_at": None,
    }

    # PUT in_progress with last_state; best_score & attempts in body must be ignored
    state_v1 = {"type": "cpu_scheduler", "t": 7, "config": {"algorithm": "RR", "quantum": 2}}
    res_put1 = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {
            "status": "in_progress",
            "last_state": state_v1,
            "best_score": 100,
            "attempts": 99,
        },
        format="json",
        **headers,
    )
    assert res_put1.status_code == 200
    d1 = res_put1.json()["data"]
    assert d1["status"] == "in_progress"
    assert d1["last_state"] == state_v1
    assert d1["best_score"] is None
    assert d1["attempts"] == 0
    assert d1["last_visited_at"] is not None
    assert d1["updated_at"] is not None

    # GET returns saved state
    res_get1 = client.get("/api/v1/experiments/cpu-scheduling/progress", **headers)
    assert res_get1.status_code == 200
    assert res_get1.json()["data"]["status"] == "in_progress"
    assert res_get1.json()["data"]["last_state"] == state_v1

    # PUT completed without last_state preserves existing last_state
    res_put2 = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "completed"},
        format="json",
        **headers,
    )
    assert res_put2.status_code == 200
    assert res_put2.json()["data"]["status"] == "completed"
    assert res_put2.json()["data"]["last_state"] == state_v1

    # Status never regresses: completed + PUT in_progress stays completed, updates last_state
    state_v2 = {"type": "cpu_scheduler", "t": 12}
    res_put3 = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": state_v2},
        format="json",
        **headers,
    )
    assert res_put3.status_code == 200
    assert res_put3.json()["data"]["status"] == "completed"
    assert res_put3.json()["data"]["last_state"] == state_v2

    # Explicit null clears last_state
    res_put4 = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "completed", "last_state": None},
        format="json",
        **headers,
    )
    assert res_put4.status_code == 200
    assert res_put4.json()["data"]["last_state"] is None
    assert ExperimentProgress.objects.filter(user=user, experiment=exp).count() == 1


@pytest.mark.django_db
def test_progress_validation_4096_vs_4097_bytes_type_mismatch_status_and_404_405_415() -> None:
    _seed_experiments()
    user = _create_user(email="progval@example.com", nickname="progval")
    headers = _auth_headers(user)
    client = APIClient()

    # Exact 4096-byte serialized JSON -> allowed
    prefix = '{"type":"cpu_scheduler","pad":"'
    suffix = '"}'
    pad_len_4096 = 4096 - len(prefix) - len(suffix)
    state_4096 = {"type": "cpu_scheduler", "pad": "a" * pad_len_4096}
    assert (
        len(json.dumps(state_4096, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        == 4096
    )
    res_ok = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": state_4096},
        format="json",
        **headers,
    )
    assert res_ok.status_code == 200

    # 4097-byte serialized JSON -> 400 VALIDATION_FAILED
    state_4097 = {"type": "cpu_scheduler", "pad": "a" * (pad_len_4096 + 1)}
    assert (
        len(json.dumps(state_4097, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        == 4097
    )
    res_big = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": state_4097},
        format="json",
        **headers,
    )
    assert res_big.status_code == 400
    assert res_big.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "last_state" in res_big.json()["error"]["details"]

    # Type mismatch -> 400
    res_mismatch = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": {"type": "url_journey", "t": 1}},
        format="json",
        **headers,
    )
    assert res_mismatch.status_code == 400
    assert res_mismatch.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "last_state" in res_mismatch.json()["error"]["details"]

    # Missing type inside last_state -> 400
    res_no_type = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": {"t": 1}},
        format="json",
        **headers,
    )
    assert res_no_type.status_code == 400
    assert "last_state" in res_no_type.json()["error"]["details"]

    # Non-dict last_state -> 400
    res_list = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": ["not", "dict"]},
        format="json",
        **headers,
    )
    assert res_list.status_code == 400

    # Invalid status (not_started) -> 400
    res_bad_status = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "not_started"},
        format="json",
        **headers,
    )
    assert res_bad_status.status_code == 400
    assert "status" in res_bad_status.json()["error"]["details"]

    # Draft / missing experiment -> 404
    assert client.get("/api/v1/experiments/draft-exp/progress", **headers).status_code == 404
    assert (
        client.put(
            "/api/v1/experiments/draft-exp/progress",
            {"status": "in_progress"},
            format="json",
            **headers,
        ).status_code
        == 404
    )
    assert client.get("/api/v1/experiments/missing/progress", **headers).status_code == 404

    # Method restriction -> 405
    res_405 = client.post(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress"},
        format="json",
        **headers,
    )
    assert res_405.status_code == 405
    assert res_405.json()["error"]["code"] == "VALIDATION_FAILED"

    # Unsupported Content-Type -> 415
    res_415 = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        data="status=in_progress",
        content_type="text/plain",
        **headers,
    )
    assert res_415.status_code == 415
    assert res_415.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_progress_put_rejects_nul_characters_in_last_state_without_mutating_db() -> None:
    exp, _ = _seed_experiments()
    user = _create_user(email="prognul@example.com", nickname="prognul")
    headers = _auth_headers(user)
    client = APIClient()

    initial_state = {"type": "cpu_scheduler", "t": 3}
    res_init = client.put(
        "/api/v1/experiments/cpu-scheduling/progress",
        {"status": "in_progress", "last_state": initial_state},
        format="json",
        **headers,
    )
    assert res_init.status_code == 200
    before = ExperimentProgress.objects.get(user=user, experiment=exp)

    nul_payloads = [
        {"type": "cpu_scheduler", "note": "a\x00b"},
        {"type": "cpu_scheduler", "k\x00": 1},
        {"type": "cpu_scheduler", "config": {"x": ["\x00"]}},
    ]
    for bad_state in nul_payloads:
        res = client.put(
            "/api/v1/experiments/cpu-scheduling/progress",
            {"status": "completed", "last_state": bad_state},
            format="json",
            **headers,
        )
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "VALIDATION_FAILED"
        assert "last_state" in res.json()["error"]["details"]

        after = ExperimentProgress.objects.get(user=user, experiment=exp)
        assert after.status == before.status
        assert after.last_state == initial_state
        assert after.updated_at == before.updated_at
