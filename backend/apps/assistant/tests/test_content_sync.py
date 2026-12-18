from __future__ import annotations

import io
import json
import secrets
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.assistant.content_sync import (
    CONTENT_SYNC_TASK_NAME,
    SyncUsageError,
    content_sync_last_key,
    record_sync_last_result,
    sync_content,
)
from apps.assistant.tasks import run_sync_and_embed
from apps.campus.models import Building
from apps.common.exceptions import ErrorCode
from apps.common.redis import get_redis, rkey
from apps.common.tasks import record_dlq
from apps.common.time import utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
)
from apps.quizzes.models import Question, QuestionConcept, QuestionSource, QuizAttempt

REPO_SCHEMAS_DIR = Path(settings.EXPERIMENT_TYPE_SCHEMAS_DIR)
REPO_BUILDINGS_YAML = Path(settings.REPO_ROOT) / "content" / "_buildings.yaml"

SAMPLE_CPU_MD = """---
slug: cpu-scheduling
building: os
title: CPU 스케줄링 실험실
type: cpu_scheduler
flagship: true
difficulty: 2
concepts: [process, cpu-scheduling, round-robin]
status: published
config:
  algorithm: FCFS
  quantum: 2
  context_switch: 0
  processes:
    - { id: P1, arrival: 0, burst: 14 }
    - { id: P2, arrival: 1, burst: 3 }
sources:
  - title: "Scheduling - Wikipedia"
    url: "https://en.wikipedia.org/wiki/Scheduling_(computing)"
    license: "CC BY-SA 4.0"
misconceptions:
  - id: sjf-always-optimal
    text: "SJF는 항상 평균 대기 시간이 가장 짧다"
    config:
      algorithm: SJF
quizzes:
  - id: q1
    kind: predict
    body: "RR과 SJF 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["RR", "SJF", "같다"]
    answer: "RR"
    hints:
      - "P1이 먼저 도착했을 때 비선점 SJF는 언제 P1을 멈출까요?"
      - "비선점 SJF는 호위 효과가 생깁니다."
      - "정답은 RR입니다."
    explanation: "P1이 혼자 도착해 호위 효과가 발생합니다."
    misconception: sjf-always-optimal
    concepts: [cpu-scheduling]
    golden_bell_ok: false
  - id: q2
    kind: ox
    body: "라운드 로빈은 선점형 스케줄링이다."
    answer: true
    hints:
      - "퀀텀이 끝나면 CPU를 넘길까요?"
      - "타임 슬라이스가 만료되면 다른 프로세스로 전환됩니다."
      - "정답은 O(true)입니다."
    explanation: "라운드 로빈은 퀀텀마다 선점합니다."
    golden_bell_ok: true
---

## 개념 소개
CPU 스케줄링은 준비 큐의 프로세스에 CPU를 배분하는 기법입니다.

## RR과 문맥 교환
라운드 로빈은 타임 퀀텀마다 문맥 교환을 수행합니다.
"""

SAMPLE_OS_CONCEPTS_YAML = """- slug: process
  name: 프로세스
  prerequisites: []
- slug: cpu-scheduling
  name: CPU 스케줄링
  prerequisites: [process]
- slug: round-robin
  name: 라운드 로빈
  prerequisites: [cpu-scheduling]
"""


def _build_temp_content(tmp_path: Path) -> tuple[Path, Path]:
    content_dir = tmp_path / "content"
    schemas_dir = tmp_path / "schemas"
    (content_dir / "os").mkdir(parents=True)
    shutil.copy(REPO_BUILDINGS_YAML, content_dir / "_buildings.yaml")
    shutil.copytree(REPO_SCHEMAS_DIR, schemas_dir)
    (content_dir / "os" / "_concepts.yaml").write_text(SAMPLE_OS_CONCEPTS_YAML, encoding="utf-8")
    (content_dir / "os" / "cpu-scheduling.md").write_text(SAMPLE_CPU_MD, encoding="utf-8")
    return content_dir, schemas_dir


def _create_user(*, email: str, nickname: str, role: str = UserRole.USER) -> tuple[User, str]:
    user = User.objects.create_user(
        email=email,
        password=f"Pass_{secrets.token_hex(4)}",
        nickname=nickname,
        role=role,
        email_verified_at=utc_now(),
    )
    token, _ = issue_access_token(user)
    return user, token


@pytest.mark.django_db
def test_sync_content_normal_and_idempotent(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "ok"
    assert report.errors == []
    assert Building.objects.count() == 12
    assert ExperimentType.objects.count() == 6
    assert ExperimentType.objects.get(key="cpu_scheduler").version == 1

    exp = Experiment.objects.get(slug="cpu-scheduling")
    assert exp.status == ExperimentStatus.PUBLISHED
    assert exp.sort_order == 1  # flagship default
    assert exp.misconceptions[0]["id"] == "sjf-always-optimal"
    # Misconception config must be merged full config
    assert exp.misconceptions[0]["config"]["algorithm"] == "SJF"
    assert exp.misconceptions[0]["config"]["quantum"] == 2
    assert len(exp.misconceptions[0]["config"]["processes"]) == 2
    assert "## 개념 소개" in exp.content
    assert exp.sources[0]["title"] == "Scheduling - Wikipedia"

    assert set(
        ExperimentConcept.objects.filter(experiment=exp).values_list("concept__slug", flat=True)
    ) == {"process", "cpu-scheduling", "round-robin"}
    assert ConceptPrerequisite.objects.filter(concept__slug="round-robin").count() == 1

    q1 = Question.objects.get(experiment=exp, key="q1")
    q2 = Question.objects.get(experiment=exp, key="q2")
    assert q1.verified is True
    assert q2.verified is True
    assert q2.answer is True
    assert set(
        QuestionConcept.objects.filter(question=q1).values_list("concept__slug", flat=True)
    ) == {"cpu-scheduling"}
    # q2 omits concepts -> defaults to all experiment concepts
    assert set(
        QuestionConcept.objects.filter(question=q2).values_list("concept__slug", flat=True)
    ) == {"process", "cpu-scheduling", "round-robin"}

    # Preserve ai_generated questions across re-sync
    ai_q = Question.objects.create(
        experiment=exp,
        key=f"ai-{secrets.token_hex(6)}",
        kind="ox",
        body="AI generated question",
        answer=False,
        hints=["h1", "h2", "h3"],
        source=QuestionSource.AI_GENERATED,
        verified=True,
    )

    # Re-run: idempotent, skips unchanged experiment by content_hash
    second = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert second.status == "ok"
    assert second.total_changes == 0
    assert second.experiments_skipped == 1
    assert Question.objects.filter(pk=ai_q.pk).exists()
    assert Question.objects.get(experiment=exp, key="q1").pk == q1.pk

    # --force rewrites even when hash matches, preserving PKs
    forced = sync_content(content_dir=content_dir, schemas_dir=schemas_dir, force=True)
    assert forced.status == "ok"
    assert forced.experiments_updated == 1
    assert forced.experiments_skipped == 0
    assert Experiment.objects.get(slug="cpu-scheduling").pk == exp.pk
    assert Question.objects.get(experiment=exp, key="q1").pk == q1.pk


@pytest.mark.django_db
def test_sync_content_validation_errors_leave_db_untouched(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # Corrupt config (quantum out of range) AND misconception config (bad algorithm) AND bad concept
    bad_md = (
        SAMPLE_CPU_MD.replace("quantum: 2", "quantum: 99")
        .replace("algorithm: SJF", "algorithm: INVALID_ALG")
        .replace("round-robin]", "nonexistent-concept]")
    )
    (content_dir / "os" / "cpu-scheduling.md").write_text(bad_md, encoding="utf-8")

    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "invalid"
    assert len(report.errors) >= 3
    # DB must remain completely untouched
    assert Building.objects.count() == 0
    assert ExperimentType.objects.count() == 0
    assert Concept.objects.count() == 0
    assert Experiment.objects.count() == 0
    assert Question.objects.count() == 0


@pytest.mark.django_db
def test_sync_content_detects_concept_cycle(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    (content_dir / "os" / "_concepts.yaml").write_text(
        "- slug: process\n  name: 프로세스\n  prerequisites: [round-robin]\n"
        "- slug: cpu-scheduling\n  name: CPU 스케줄링\n  prerequisites: [process]\n"
        "- slug: round-robin\n  name: 라운드 로빈\n  prerequisites: [cpu-scheduling]\n",
        encoding="utf-8",
    )
    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "invalid"
    assert any("순환" in err.message for err in report.errors)
    assert Concept.objects.count() == 0


@pytest.mark.django_db
def test_sync_content_missing_file_demotes_to_draft_and_restore_republishes(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    first = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert first.status == "ok"

    md_path = content_dir / "os" / "cpu-scheduling.md"
    saved_text = md_path.read_text(encoding="utf-8")
    md_path.unlink()

    demoted = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert demoted.status == "ok"
    assert demoted.experiments_demoted == 1
    exp = Experiment.objects.get(slug="cpu-scheduling")
    assert exp.status == ExperimentStatus.DRAFT
    assert list(Question.objects.filter(experiment=exp).values_list("verified", flat=True)) == [
        False,
        False,
    ]

    # Restore exact same file (same content_hash!) -> must re-publish even without --force
    md_path.write_text(saved_text, encoding="utf-8")
    restored = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert restored.status == "ok"
    assert restored.experiments_updated == 1
    exp.refresh_from_db()
    assert exp.status == ExperimentStatus.PUBLISHED


@pytest.mark.django_db
def test_sync_content_refuses_deleting_quiz_with_attempts(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"

    user, _ = _create_user(email="quiz-owner@example.com", nickname="quizowner")
    q2 = Question.objects.get(experiment__slug="cpu-scheduling", key="q2")
    QuizAttempt.objects.create(
        user=user,
        question=q2,
        answer=True,
        is_correct=True,
        hint_level=0,
    )

    # Remove q2 and also modify title to prove full transaction rollback on conflict
    without_q2 = SAMPLE_CPU_MD.split("  - id: q2")[0] + "---\n\n## 개념 소개\n수정 본문\n"
    without_q2 = without_q2.replace("CPU 스케줄링 실험실", "변경된 제목")
    (content_dir / "os" / "cpu-scheduling.md").write_text(without_q2, encoding="utf-8")

    conflict = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert conflict.status == "conflict"
    assert any("quizzes.q2" in err.field for err in conflict.errors)

    # Entire transaction rolled back: title unchanged, q2 still exists
    exp = Experiment.objects.get(slug="cpu-scheduling")
    assert exp.title == "CPU 스케줄링 실험실"
    assert Question.objects.filter(pk=q2.pk).exists()


@pytest.mark.django_db
def test_sync_content_preserves_collected_concepts_and_content_precedence(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # Pre-seed two collected concepts: one unrelated, one colliding with content slug `process`
    Concept.objects.create(
        slug="virtual-memory",
        name="가상 메모리",
        summary="수집된 요약",
        origin=ConceptOrigin.COLLECTED,
    )
    colliding = Concept.objects.create(
        slug="process",
        name="프로세스(수집)",
        summary="위키백과 프로세스 요약",
        origin=ConceptOrigin.COLLECTED,
    )

    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "ok"

    # Unrelated collected concept stays untouched
    vm = Concept.objects.get(slug="virtual-memory")
    assert vm.origin == ConceptOrigin.COLLECTED
    assert vm.summary == "수집된 요약"

    # Same-slug concept promoted to origin=content while keeping PK & existing summary
    colliding.refresh_from_db()
    assert colliding.origin == ConceptOrigin.CONTENT
    assert colliding.name == "프로세스"
    assert colliding.summary == "위키백과 프로세스 요약"


@pytest.mark.django_db(transaction=True)
def test_sync_content_invalidates_public_cache_on_commit_only(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    redis_client = get_redis()
    cache_key = rkey("cache", "labs", "dummyhash")
    redis_client.set(cache_key, '{"status":200}', ex=60)

    # dry-run must NOT invalidate cache
    dry = sync_content(content_dir=content_dir, schemas_dir=schemas_dir, dry_run=True)
    assert dry.status == "ok"
    assert Experiment.objects.count() == 0
    assert redis_client.get(cache_key) is not None

    # Real sync commits and invalidates cache via transaction.on_commit
    real = sync_content(content_dir=content_dir, schemas_dir=schemas_dir, dry_run=False)
    assert real.status == "ok"
    assert Experiment.objects.count() == 1
    assert redis_client.get(cache_key) is None


@pytest.mark.django_db
def test_sync_content_management_command_options(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # Dry-run JSON output
    out = io.StringIO()
    call_command(
        "sync_content",
        "--dry-run",
        "--only",
        "os",
        "--json",
        "--content-dir",
        str(content_dir),
        "--schemas-dir",
        str(schemas_dir),
        stdout=out,
    )
    payload = json.loads(out.getvalue())
    assert payload["status"] == "ok"
    assert payload["dry_run"] is True
    assert payload["only"] == "os"
    assert payload["experiments_created"] == 1
    assert Experiment.objects.count() == 0

    # Unknown --only returns exit code 2
    with pytest.raises(CommandError) as exc_info:
        call_command(
            "sync_content",
            "--only",
            "unknown-building",
            "--content-dir",
            str(content_dir),
            "--schemas-dir",
            str(schemas_dir),
        )
    assert exc_info.value.returncode == 2

    with pytest.raises(SyncUsageError):
        sync_content(content_dir=content_dir, schemas_dir=schemas_dir, only="unknown-building")


@pytest.mark.django_db
def test_admin_content_sync_api_permissions_and_flow(
    api_client: APIClient,
    tmp_path: Path,
) -> None:
    # Anonymous -> 401
    assert api_client.get("/api/v1/admin/content/sync").status_code == 401
    assert api_client.post("/api/v1/admin/content/sync", data={}, format="json").status_code == 401

    # Regular user -> 403
    _user, user_token = _create_user(email="sync-user@example.com", nickname="syncuser")
    assert (
        api_client.get(
            "/api/v1/admin/content/sync",
            HTTP_AUTHORIZATION=f"Bearer {user_token}",
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            "/api/v1/admin/content/sync",
            data={},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {user_token}",
        ).status_code
        == 403
    )

    # Admin
    admin, admin_token = _create_user(
        email="sync-admin@example.com",
        nickname="syncadmin",
        role=UserRole.ADMIN,
    )

    # Initial GET -> empty status
    res0 = api_client.get(
        "/api/v1/admin/content/sync",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert res0.status_code == 200
    assert res0.json()["data"] == {
        "pending": 0,
        "last_result": None,
        "recent_failures": [],
    }

    # Validation error (invalid slug / non-bool force) -> 400
    bad_res = api_client.post(
        "/api/v1/admin/content/sync",
        data={"only": "BAD_SLUG!", "force": "yes"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert bad_res.status_code == 400
    assert bad_res.json()["error"]["code"] == ErrorCode.VALIDATION_FAILED.value

    # POST dispatches Celery task and returns 202 {message_id, requested_at, only, force}
    with patch("apps.assistant.views.sync_and_embed_content_task.apply_async") as mock_apply:
        post_res = api_client.post(
            "/api/v1/admin/content/sync",
            data={"only": "os", "force": True},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
    assert post_res.status_code == 202
    post_data = post_res.json()["data"]
    assert post_data["only"] == "os"
    assert post_data["force"] is True
    assert post_data["message_id"]
    assert mock_apply.call_count == 1
    assert mock_apply.call_args.kwargs["kwargs"] == {
        "only": "os",
        "force": True,
        "ref": None,
        "requested_by": f"user:{admin.id}",
    }

    # Run service directly and verify GET reflects 9-field content:sync:last + DLQ
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    with (
        override_settings(
            CONTENT_ROOT=str(content_dir),
            EXPERIMENT_TYPE_SCHEMAS_DIR=str(schemas_dir),
        ),
        patch("apps.assistant.tasks.reconcile_rag_chunks") as mock_embed,
    ):
        mock_embed.return_value.to_dict.return_value = {"chunks_created": 2}
        run_sync_and_embed(
            message_id=post_data["message_id"],
            only="os",
            force=True,
            requested_by=f"user:{admin.id}",
        )
    assert mock_embed.call_count == 1

    raw_hash = get_redis().hgetall(content_sync_last_key())
    assert set(raw_hash.keys()) == {
        "message_id",
        "status",
        "finished_at",
        "only",
        "force",
        "requested_by",
        "total_changes",
        "warnings",
        "errors",
    }

    record_dlq(
        CONTENT_SYNC_TASK_NAME,
        {"message_id": "dlq-1", "only": "os", "requested_by": "ci"},
        "invalid: errors=1",
    )

    res1 = api_client.get(
        "/api/v1/admin/content/sync",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert res1.status_code == 200
    status_data = res1.json()["data"]
    assert status_data["last_result"]["message_id"] == post_data["message_id"]
    assert status_data["last_result"]["status"] == "ok"
    assert status_data["last_result"]["only"] == "os"
    assert status_data["last_result"]["force"] is True
    assert status_data["last_result"]["requested_by"] == f"user:{admin.id}"
    assert status_data["last_result"]["total_changes"] > 0
    assert len(status_data["recent_failures"]) == 1
    assert status_data["recent_failures"][0]["message_id"] == "dlq-1"

    # Verify record_sync_last_result converts empty only/requested_by to null in GET
    report_empty = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    record_sync_last_result(message_id="m-2", report=report_empty, requested_by=None)
    res2 = api_client.get(
        "/api/v1/admin/content/sync",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert res2.json()["data"]["last_result"]["only"] is None
    assert res2.json()["data"]["last_result"]["requested_by"] is None


@pytest.mark.django_db
def test_sync_content_rejects_duplicate_choices_l1(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    dup_md = SAMPLE_CPU_MD.replace(
        'choices: ["RR", "SJF", "같다"]', 'choices: ["RR", "RR", "같다"]'
    )
    (content_dir / "os" / "cpu-scheduling.md").write_text(dup_md, encoding="utf-8")

    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "invalid"
    assert any(err.field == "quizzes[0].choices" for err in report.errors)
    assert any(err.field == "quizzes[0].answer" for err in report.errors)
    assert Experiment.objects.count() == 0
    assert Question.objects.count() == 0


@pytest.mark.django_db
def test_sync_content_retire_preserves_collected_prereq_and_concept_source_l5(
    tmp_path: Path,
) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # Pre-seed a collected concept with ConceptSource that collides with content `round-robin`
    promoted = Concept.objects.create(
        slug="round-robin",
        name="라운드 로빈(수집)",
        summary="수집 요약",
        origin=ConceptOrigin.COLLECTED,
    )
    ConceptSource.objects.create(
        concept=promoted,
        source_url="https://en.wikipedia.org/wiki/Round-robin_scheduling",
        license="CC BY-SA 4.0",
        fetched_at=utc_now(),
    )
    # Sync -> `round-robin` promoted to origin=content, `process` created as origin=content
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"
    promoted.refresh_from_db()
    assert promoted.origin == ConceptOrigin.CONTENT

    # Create a collected concept whose prerequisite is content concept `process`
    process_concept = Concept.objects.get(slug="process")
    collected_dep = Concept.objects.create(
        slug="deadlock-cs",
        name="교착 상태",
        summary="수집된 교착 상태 설명",
        origin=ConceptOrigin.COLLECTED,
    )
    link = ConceptPrerequisite.objects.create(concept=collected_dep, prerequisite=process_concept)

    # Remove the experiment file and retire `process` and `round-robin` from _concepts.yaml
    (content_dir / "os" / "cpu-scheduling.md").unlink()
    # Delete the draft experiment so ExperimentConcept doesn't mask the prereq/source checks
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"
    ExperimentConcept.objects.all().delete()
    QuestionConcept.objects.all().delete()

    (content_dir / "os" / "_concepts.yaml").write_text(
        "- slug: cpu-scheduling\n  name: CPU 스케줄링\n  prerequisites: []\n",
        encoding="utf-8",
    )
    report = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert report.status == "ok"

    # (a) `process` is kept with warning because collected concept `deadlock-cs` depends on it
    assert Concept.objects.filter(pk=process_concept.pk).exists()
    assert ConceptPrerequisite.objects.filter(pk=link.pk).exists()
    assert any(
        w.field == "concepts.process" and "concept_prerequisites" in w.message
        for w in report.warnings
    )

    # (b) `round-robin` has ConceptSource -> NOT deleted, reverted to origin=collected
    promoted.refresh_from_db()
    assert promoted.origin == ConceptOrigin.COLLECTED
    assert ConceptSource.objects.filter(concept=promoted).count() == 1
    assert any(
        w.field == "concepts.round-robin" and "origin=collected" in w.message
        for w in report.warnings
    )


@pytest.mark.django_db
def test_sync_content_counters_and_invalid_dlq_locations_n1_n4(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # N1: fresh sync counts prerequisite links separately, NOT in concepts_updated
    first = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert first.status == "ok"
    assert first.concepts_created == 3
    assert first.concepts_updated == 0
    assert first.concept_prerequisites_changed == 2

    # N1: conflict rollback reports total_changes == 0
    user, _ = _create_user(email="n1-owner@example.com", nickname="n1owner")
    q2 = Question.objects.get(experiment__slug="cpu-scheduling", key="q2")
    QuizAttempt.objects.create(user=user, question=q2, answer=True, is_correct=True, hint_level=0)
    without_q2 = SAMPLE_CPU_MD.split("  - id: q2")[0] + "---\n\n## 개념 소개\n수정\n"
    (content_dir / "os" / "cpu-scheduling.md").write_text(without_q2, encoding="utf-8")
    conflict = sync_content(content_dir=content_dir, schemas_dir=schemas_dir)
    assert conflict.status == "conflict"
    assert conflict.total_changes == 0

    # N4: invalid sync records only file:field locations (max 20, no raw content) in DLQ & log
    secret_marker = "SECRET_BODY_TEXT_DO_NOT_LOG"
    bad_md = SAMPLE_CPU_MD.replace("quantum: 2", "quantum: 999").replace(
        "CPU 스케줄링은 준비 큐의 프로세스에 CPU를 배분하는 기법입니다.",
        secret_marker,
    )
    (content_dir / "os" / "cpu-scheduling.md").write_text(bad_md, encoding="utf-8")
    with (
        override_settings(
            CONTENT_ROOT=str(content_dir),
            EXPERIMENT_TYPE_SCHEMAS_DIR=str(schemas_dir),
        ),
        caplog.at_level("WARNING", logger="apps.assistant.tasks"),
    ):
        run_sync_and_embed(
            message_id="invalid-n4",
            only="os",
            force=False,
            requested_by="user:1",
        )

    raw_dlq = get_redis().lrange(rkey("dlq", CONTENT_SYNC_TASK_NAME), 0, 0)
    assert len(raw_dlq) == 1
    entry = json.loads(raw_dlq[0])
    locations = entry["payload"]["error_locations"]
    assert locations == [
        "os/cpu-scheduling.md: config.quantum",
        "os/cpu-scheduling.md: misconceptions[0].config.quantum",
    ]
    assert len(locations) <= 20
    assert secret_marker not in raw_dlq[0]
    assert "os/cpu-scheduling.md: config.quantum" in caplog.text
    assert secret_marker not in caplog.text
