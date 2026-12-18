from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.assistant.chunking import MAX_CHUNK_CHARS, chunk_experiment
from apps.assistant.content_sync import CONTENT_SYNC_TASK_NAME, sync_content
from apps.assistant.embed import _build_batches, reconcile_rag_chunks
from apps.assistant.models import RagChunk
from apps.assistant.tasks import sync_and_embed_content_task
from apps.assistant.tests.test_content_sync import _build_temp_content
from apps.common.exceptions import ErrorCode, ServiceUnavailable
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    ConceptSource,
    Experiment,
    ExperimentStatus,
)


def _det_vector(text: str, dim: int = 1536) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    vals = [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(dim)]
    norm = sum(v * v for v in vals) ** 0.5 or 1.0
    return [v / norm for v in vals]


def _make_embed_transport(
    *,
    model: str = "mock",
    dim: int = 1536,
    seen_embed_batches: list[list[str]] | None = None,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/internal/embed":
            return httpx.Response(
                200,
                json={"model": model, "dim": dim, "ai_mode": "mock" if model == "mock" else "live"},
            )
        if request.method == "POST" and request.url.path == "/internal/embed":
            body = json.loads(request.content.decode("utf-8"))
            assert body["purpose"] == "content"
            texts = body["texts"]
            if seen_embed_batches is not None:
                seen_embed_batches.append(texts)
            vectors = [_det_vector(t, dim) for t in texts]
            return httpx.Response(
                200,
                json={"vectors": vectors, "model": model, "dim": dim, "tokens": len(texts) * 10},
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    return httpx.MockTransport(handler)


def test_chunk_experiment_h2_code_fence_and_oversize_split() -> None:
    md = (
        "도입부 설명입니다.\n\n"
        "## 첫 번째 절\n"
        "### 하위 소제목은 유지\n"
        "```python\n"
        "## 코드 펜스 안의 ## 은 분할하지 않는다\n"
        "print('hi')\n"
        "```\n\n"
        "## 긴 절\n" + "\n\n".join([f"문단 {i}: " + ("가나다라 " * 80) for i in range(6)])
    )
    chunks = chunk_experiment("CPU 스케줄링", md)
    headings = [c.heading for c in chunks]
    assert headings[0] == "CPU 스케줄링"
    assert headings[1] == "첫 번째 절"
    assert "## 코드 펜스 안의 ## 은 분할하지 않는다" in chunks[1].content
    assert "### 하위 소제목은 유지" in chunks[1].content

    long_chunks = [c for c in chunks if c.heading == "긴 절"]
    assert len(long_chunks) >= 2
    prefix_len = len("CPU 스케줄링 — 긴 절\n\n")
    for ch in long_chunks:
        assert len(ch.content) - prefix_len <= MAX_CHUNK_CHARS
        assert ch.content_hash == hashlib.sha256(ch.content.encode("utf-8")).hexdigest()


def test_build_batches_respects_count_and_char_limits() -> None:
    # 70 short texts -> 2 batches (64 + 6)
    batches_count = _build_batches(["hello"] * 70)
    assert [len(b) for b in batches_count] == [64, 6]

    # 30 texts of 4,000 chars -> 120,000 total chars > 100,000 -> 2 batches (25 + 5)
    batches_chars = _build_batches(["a" * 4000] * 30)
    assert [len(b) for b in batches_chars] == [25, 5]
    for batch in batches_chars:
        assert sum(len(t) for t in batch) <= 100_000


@pytest.mark.django_db
def test_reconcile_rag_chunks_incremental_draft_deletion_and_model_change(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"

    # Also seed a collected concept with source
    collected = Concept.objects.create(
        slug="paging",
        name="페이징",
        summary="메모리를 고정 크기 페이지로 나누는 기법입니다.",
        building=Experiment.objects.get(slug="cpu-scheduling").building,
        origin=ConceptOrigin.COLLECTED,
    )
    ConceptSource.objects.create(
        concept=collected,
        source_url="https://en.wikipedia.org/wiki/Memory_paging",
        license="CC BY-SA 4.0",
        fetched_at=utc_now(),
    )

    batches1: list[list[str]] = []
    report1 = reconcile_rag_chunks(
        transport=_make_embed_transport(model="mock", seen_embed_batches=batches1)
    )
    assert report1.embed_model == "mock"
    assert report1.chunks_created == 3  # 2 experiment sections + 1 collected concept
    assert report1.chunks_deleted == 0
    assert report1.chunks_kept == 0
    assert len(batches1) == 1
    assert RagChunk.objects.filter(experiment__slug="cpu-scheduling").count() == 2
    concept_chunk = RagChunk.objects.get(experiment__isnull=True, concept=collected)
    assert concept_chunk.source_url == "https://en.wikipedia.org/wiki/Memory_paging"
    assert concept_chunk.license == "CC BY-SA 4.0"

    # Re-run unchanged -> embeds ZERO new chunks, keeps all 3
    batches2: list[list[str]] = []
    report2 = reconcile_rag_chunks(
        transport=_make_embed_transport(model="mock", seen_embed_batches=batches2)
    )
    assert report2.chunks_kept == 3
    assert report2.chunks_created == 0
    assert report2.chunks_deleted == 0
    assert batches2 == []

    # Edit only one section of the experiment -> embeds ONLY the 1 changed chunk
    exp = Experiment.objects.get(slug="cpu-scheduling")
    exp.content = exp.content.replace(
        "라운드 로빈은 타임 퀀텀마다 문맥 교환을 수행합니다.",
        "라운드 로빈은 짧은 퀀텀에서 문맥 교환 오버헤드가 커집니다.",
    )
    exp.save(update_fields=["content", "updated_at"])

    batches3: list[list[str]] = []
    report3 = reconcile_rag_chunks(
        transport=_make_embed_transport(model="mock", seen_embed_batches=batches3)
    )
    assert report3.chunks_kept == 2  # 1 unchanged exp section + 1 collected concept
    assert report3.chunks_created == 1
    assert report3.chunks_deleted == 1
    assert len(batches3) == 1 and len(batches3[0]) == 1

    # Switch embedding model -> re-embeds ALL chunks (3 deleted, 3 created)
    batches4: list[list[str]] = []
    report4 = reconcile_rag_chunks(
        transport=_make_embed_transport(
            model="text-embedding-3-large",
            seen_embed_batches=batches4,
        )
    )
    assert report4.embed_model == "text-embedding-3-large"
    assert report4.chunks_kept == 0
    assert report4.chunks_created == 3
    assert report4.chunks_deleted == 3
    assert set(RagChunk.objects.values_list("embed_model", flat=True)) == {"text-embedding-3-large"}

    # Demote experiment to draft -> deletes all experiment chunks, keeps collected concept chunk
    exp.status = ExperimentStatus.DRAFT
    exp.save(update_fields=["status", "updated_at"])

    batches5: list[list[str]] = []
    report5 = reconcile_rag_chunks(
        transport=_make_embed_transport(
            model="text-embedding-3-large",
            seen_embed_batches=batches5,
        )
    )
    assert report5.chunks_deleted == 2
    assert report5.chunks_created == 0
    assert batches5 == []
    assert RagChunk.objects.filter(experiment=exp).count() == 0
    assert RagChunk.objects.filter(experiment__isnull=True, concept=collected).count() == 1


@pytest.mark.django_db
def test_embed_content_management_command_dry_run_and_all(tmp_path: Path) -> None:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"

    transport = _make_embed_transport(model="mock")
    with (
        patch(
            "apps.assistant.proxy.get_embed_model",
            side_effect=lambda **kw: {
                "model": "mock",
                "dim": 1536,
                "ai_mode": "mock",
            },
        ),
        patch(
            "apps.assistant.proxy.embed",
            side_effect=lambda texts, **kw: {
                "vectors": [_det_vector(t) for t in texts],
                "model": "mock",
                "dim": 1536,
                "tokens": len(texts) * 5,
            },
        ) as mock_embed,
    ):
        del transport
        # --dry-run does not call embed or create rows
        out_dry = io.StringIO()
        call_command("embed_content", "--dry-run", "--only", "os", "--json", stdout=out_dry)
        dry_data = json.loads(out_dry.getvalue())
        assert dry_data["dry_run"] is True
        assert dry_data["chunks_created"] == 2
        assert mock_embed.call_count == 0
        assert RagChunk.objects.count() == 0

        # Real run creates 2 chunks
        out_real = io.StringIO()
        call_command("embed_content", "--only", "os", "--json", stdout=out_real)
        real_data = json.loads(out_real.getvalue())
        assert real_data["chunks_created"] == 2
        assert mock_embed.call_count == 1
        assert RagChunk.objects.count() == 2

        # --all rebuilds all 2 chunks
        out_all = io.StringIO()
        call_command("embed_content", "--all", "--json", stdout=out_all)
        all_data = json.loads(out_all.getvalue())
        assert all_data["all_rebuild"] is True
        assert all_data["chunks_deleted"] == 2
        assert all_data["chunks_created"] == 2
        assert mock_embed.call_count == 2


@pytest.mark.django_db
def test_celery_sync_and_embed_task_retries_transient_and_records_dlq(tmp_path: Path) -> None:
    from celery.exceptions import Retry

    content_dir, schemas_dir = _build_temp_content(tmp_path)

    # First transient failure triggers exponential backoff retry (countdown=2)
    with (
        override_settings(
            CONTENT_ROOT=str(content_dir),
            EXPERIMENT_TYPE_SCHEMAS_DIR=str(schemas_dir),
            CELERY_TASK_ALWAYS_EAGER=True,
            CELERY_TASK_EAGER_PROPAGATES=True,
        ),
        patch(
            "apps.assistant.tasks.reconcile_rag_chunks",
            side_effect=ServiceUnavailable(code=ErrorCode.AI_UNAVAILABLE, message="proxy down"),
        ),
        pytest.raises(Retry),
    ):
        sync_and_embed_content_task.apply(
            kwargs={"only": "os", "force": False, "requested_by": "admin"}
        ).get()

    # After max_retries exhausted, records failure to DLQ and re-raises
    with (
        override_settings(
            CONTENT_ROOT=str(content_dir),
            EXPERIMENT_TYPE_SCHEMAS_DIR=str(schemas_dir),
            CELERY_TASK_ALWAYS_EAGER=True,
            CELERY_TASK_EAGER_PROPAGATES=True,
        ),
        patch(
            "apps.assistant.tasks.reconcile_rag_chunks",
            side_effect=ServiceUnavailable(code=ErrorCode.AI_UNAVAILABLE, message="proxy down"),
        ),
        pytest.raises(ServiceUnavailable),
    ):
        sync_and_embed_content_task.apply(
            kwargs={"only": "os", "force": False, "requested_by": "admin"},
            retries=3,
        ).get()

    dlq_entries = get_redis().lrange(rkey("dlq", CONTENT_SYNC_TASK_NAME), 0, -1)
    assert len(dlq_entries) == 1
    entry = json.loads(dlq_entries[0])
    assert entry["task_name"] == CONTENT_SYNC_TASK_NAME
    assert entry["payload"]["only"] == "os"
    assert "proxy down" in entry["error"]


@pytest.mark.django_db
def test_embed_dim_pinned_to_schema_and_system_check_l4(tmp_path: Path) -> None:
    from django.core.checks import run_checks

    # System check passes at 1536 and fails with migration guidance when EMBED_DIM != 1536
    with override_settings(EMBED_DIM=1536):
        assert not [e for e in run_checks() if e.id == "assistant.E001"]

    with override_settings(EMBED_DIM=1024):
        errors = [e for e in run_checks() if e.id == "assistant.E001"]
        assert len(errors) == 1
        assert "1536" in errors[0].msg
        assert "migration" in (errors[0].hint or "").lower()

        # Even if EMBED_DIM=1024 and proxy returns 1024, reconcile fails with dimension_mismatch
        # instead of crashing on DB bulk_create DataError
        content_dir, schemas_dir = _build_temp_content(tmp_path)
        assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"
        with pytest.raises(ServiceUnavailable) as exc_info:
            reconcile_rag_chunks(transport=_make_embed_transport(model="mock", dim=1024))
        assert exc_info.value.code == ErrorCode.AI_UNAVAILABLE
        assert exc_info.value.details == {
            "reason": "dimension_mismatch",
            "expected_dimensions": 1536,
            "actual_dimensions": 1024,
        }
