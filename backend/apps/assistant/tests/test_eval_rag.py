from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from apps.assistant import evals, rag
from apps.assistant.chunking import chunk_experiment
from apps.assistant.content_sync import _split_frontmatter, sync_content
from apps.assistant.models import EMBEDDING_DIMENSIONS, RagChunk
from apps.labs.models import Experiment, ExperimentStatus

CONTENT_DIR = Path(settings.REPO_ROOT) / "content"
LIVE_MODEL = "text-embedding-3-large"


def _published_sections() -> dict[str, set[str]]:
    """content/의 공개 실험마다 실제 청크가 갖게 될 절 제목."""
    sections: dict[str, set[str]] = {}
    for path in CONTENT_DIR.glob("*/*.md"):
        parsed = _split_frontmatter(path.read_text(encoding="utf-8"))
        if parsed is None:
            continue
        meta = yaml.safe_load(parsed[0])
        if meta["status"] == "published":
            chunks = chunk_experiment(meta["title"], parsed[1])
            sections[meta["slug"]] = {chunk.heading for chunk in chunks}
    return sections


# ── 평가 세트가 콘텐츠와 맞는지 ──


def test_questions_point_to_existing_published_sections() -> None:
    sections = _published_sections()
    for question in evals.load_questions():
        assert question.experiment in sections, question.id
        for slug, heading in question.answers:
            assert heading in sections.get(slug, set()), f"{question.id}: {slug} | {heading}"


def test_every_published_experiment_has_core_and_casual_question() -> None:
    questions = evals.load_questions()
    for kind in ("core", "casual"):
        covered = [q.experiment for q in questions if q.kind == kind]
        assert sorted(covered) == sorted(_published_sections()), kind


def test_cross_questions_are_asked_on_another_experiment() -> None:
    cross = [q for q in evals.load_questions() if q.kind == "cross"]
    assert cross
    for question in cross:
        assert question.experiment not in {slug for slug, _ in question.answers}, question.id


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "unknown"},
        {"answers": []},
        {"kind": "uncovered"},
        {"points": []},
        {"question": " "},
    ],
)
def test_load_questions_rejects_broken_rows(tmp_path: Path, change: dict[str, Any]) -> None:
    row = {
        "id": "a",
        "kind": "core",
        "experiment": "cpu-scheduling",
        "question": "질문",
        "answers": [{"experiment": "cpu-scheduling", "heading": "결과 해석"}],
        "points": ["요지"],
    }
    path = tmp_path / "questions.yaml"
    path.write_text(yaml.safe_dump({"questions": [row]}, allow_unicode=True), encoding="utf-8")
    assert len(evals.load_questions(path)) == 1

    path.write_text(
        yaml.safe_dump({"questions": [row | change]}, allow_unicode=True), encoding="utf-8"
    )
    with pytest.raises(evals.EvalSetError):
        evals.load_questions(path)


# ── 점수 계산 ──


def test_score_question_uses_first_matching_section() -> None:
    ranked = [("os", "개념 소개"), ("os", "결과 해석"), ("net", "결과 해석"), ("os", "관찰 포인트")]
    score = evals.score_question(ranked, [("os", "관찰 포인트"), ("os", "결과 해석")])
    assert score == evals.QuestionScore(rank=2, experiment_share=0.75)

    # 절 제목이 같아도 실험이 다르면 정답이 아니다.
    miss = evals.score_question(ranked, [("db", "결과 해석")])
    assert miss == evals.QuestionScore(rank=None, experiment_share=0.0)
    assert evals.score_question([], [("db", "결과 해석")]) == evals.QuestionScore(None, 0.0)


def test_summarize_hit_and_mrr() -> None:
    scores = [
        evals.QuestionScore(1, 1.0),
        evals.QuestionScore(2, 0.6),
        evals.QuestionScore(5, 0.4),
        evals.QuestionScore(None, 0.0),
    ]
    summary = evals.summarize(scores)
    assert summary.count == 4
    assert summary.hit_at_1 == 0.25
    assert summary.hit_at_5 == 0.75
    assert summary.mrr == pytest.approx((1 + 0.5 + 0.2) / 4)
    assert summary.experiment_share == pytest.approx(0.5)
    assert evals.summarize([]).count == 0


# ── 관리 명령 (GMS를 부르지 않는다) ──


def _vector(axis: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[axis] = 1.0
    return vector


@pytest.fixture
def chunked_content(db: None) -> None:
    assert sync_content().status == "ok"
    axis = 0
    for experiment in Experiment.objects.filter(status=ExperimentStatus.PUBLISHED):
        for chunk in chunk_experiment(experiment.title, experiment.content):
            RagChunk.objects.create(
                experiment=experiment,
                heading=chunk.heading,
                content=chunk.content,
                content_hash=chunk.content_hash,
                embedding=_vector(axis),
                embed_model=LIVE_MODEL,
            )
            axis += 1


def _run_json() -> dict[str, Any]:
    out = io.StringIO()
    call_command("eval_rag", "--json", stdout=out)
    return json.loads(out.getvalue())


def _fake_embed(texts: list[str], *, purpose: str) -> dict[str, Any]:
    """질문마다 첫 번째 정답 절의 벡터를 돌려준다(정답이 없으면 아무 청크와도 다른 축)."""
    assert purpose == "query"
    questions = evals.load_questions()
    assert len(texts) == len(questions)
    vectors = []
    for question in questions:
        vector = _vector(EMBEDDING_DIMENSIONS - 1)
        if question.answers:
            slug, heading = question.answers[0]
            chunk = RagChunk.objects.filter(experiment__slug=slug, heading=heading).first()
            assert chunk is not None
            vector = [float(x) for x in chunk.embedding]
        vectors.append(vector)
    return {"model": LIVE_MODEL, "vectors": vectors, "tokens": 1}


@pytest.mark.usefixtures("chunked_content")
@override_settings(LLM_MODE="mock")
def test_mock_mode_measures_keyword_only() -> None:
    with patch("apps.assistant.proxy.embed") as embed:
        report = _run_json()
        out = io.StringIO()
        call_command("eval_rag", stdout=out)
    embed.assert_not_called()
    assert "live가 아니에요" in report["hybrid_skipped"]
    assert set(report["results"]) == {"keyword"}
    assert "hybrid는 재지 않았어요" in out.getvalue()


@pytest.mark.usefixtures("chunked_content")
@override_settings(LLM_MODE="live")
def test_mock_proxy_vectors_are_not_scored() -> None:
    fake = {"model": "mock", "vectors": [_vector(0)] * len(evals.load_questions()), "tokens": 1}
    with patch("apps.assistant.proxy.embed", return_value=fake):
        report = _run_json()
    assert "ai-proxy가 mock" in report["hybrid_skipped"]
    assert set(report["results"]) == {"keyword"}


@pytest.mark.usefixtures("chunked_content")
@override_settings(LLM_MODE="live")
def test_chunks_from_another_model_block_hybrid() -> None:
    stale = RagChunk.objects.order_by("id").first()
    assert stale is not None
    RagChunk.objects.filter(pk=stale.pk).update(embed_model="mock")
    with patch("apps.assistant.proxy.embed", side_effect=_fake_embed):
        report = _run_json()
    assert "1개" in report["hybrid_skipped"]
    assert set(report["results"]) == {"keyword"}


@pytest.mark.usefixtures("chunked_content")
@override_settings(LLM_MODE="live")
def test_live_mode_searches_like_chat_and_does_not_write() -> None:
    before = list(RagChunk.objects.order_by("id").values_list("id", "content_hash"))
    with (
        patch("apps.assistant.proxy.embed", side_effect=_fake_embed) as embed,
        patch("apps.assistant.rag.search", wraps=rag.search) as search,
    ):
        report = _run_json()

    embed.assert_called_once()
    for call in search.call_args_list:
        assert call.kwargs["include_concepts"] is False
        assert call.kwargs["limit"] == 5
        assert call.kwargs["allow_embed"] is False
        assert call.kwargs["experiment_slug"]
    assert report["hybrid_skipped"] is None
    hybrid = {row["id"]: row for row in report["results"]["hybrid"]}
    # 정답 벡터를 그대로 넣었으므로 같은 화면 질문은 모두 상위 5개 안에 든다.
    assert report["summary"]["hybrid"]["core"]["hit_at_5"] == 1.0
    assert report["summary"]["hybrid"]["casual"]["hit_at_5"] == 1.0
    # 자료에 없는 질문은 점수에서 뺀다.
    scored = [q for q in evals.load_questions() if q.kind != "uncovered"]
    assert report["summary"]["hybrid"]["all"]["count"] == len(scored) < len(hybrid)
    assert hybrid["uncovered-gc"]["rank"] is None
    assert hybrid["uncovered-gc"]["experiment_share"] is None
    assert list(RagChunk.objects.order_by("id").values_list("id", "content_hash")) == before


@pytest.mark.django_db
@override_settings(LLM_MODE="mock")
def test_command_stops_when_content_is_not_ready() -> None:
    with pytest.raises(CommandError, match="sync_content"):
        call_command("eval_rag", stdout=io.StringIO())
    assert sync_content().status == "ok"
    with pytest.raises(CommandError, match="embed_content"):
        call_command("eval_rag", stdout=io.StringIO())
