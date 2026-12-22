"""조교 RAG 평가 세트와 점수 계산 (06-ai.md §5)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

QUESTIONS_PATH = Path(__file__).resolve().parent / "rag_questions.yaml"

KIND_UNCOVERED = "uncovered"
KINDS = ("core", "casual", "cross", KIND_UNCOVERED)

# 청크 하나를 (실험 slug, 절 제목)으로 나타낸다.
Section = tuple[str, str]


class EvalSetError(ValueError):
    """평가 세트의 형식이 잘못됐을 때."""


@dataclass(frozen=True, slots=True)
class EvalQuestion:
    id: str
    kind: str
    experiment: str
    question: str
    answers: tuple[Section, ...]
    points: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class QuestionScore:
    rank: int | None  # 정답 절이 처음 나온 순위(1부터). 상위 목록에 없으면 None
    experiment_share: float  # 상위 목록에서 정답 실험의 청크가 차지하는 비율


@dataclass(frozen=True, slots=True)
class Summary:
    count: int
    hit_at_1: float
    hit_at_5: float
    mrr: float
    experiment_share: float


def _text(raw: dict[str, Any], key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvalSetError(f"{where}: {key}가 비어 있어요.")
    return value.strip()


def load_questions(path: Path = QUESTIONS_PATH) -> list[EvalQuestion]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise EvalSetError("questions 목록이 비어 있어요.")

    questions: list[EvalQuestion] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows, start=1):
        if not isinstance(raw, dict):
            raise EvalSetError(f"{index}번째 질문의 형식이 잘못됐어요.")
        question_id = _text(raw, "id", f"{index}번째 질문")
        if question_id in seen:
            raise EvalSetError(f"{question_id}: id가 겹쳐요.")
        seen.add(question_id)

        kind = _text(raw, "kind", question_id)
        if kind not in KINDS:
            raise EvalSetError(f"{question_id}: 알 수 없는 kind예요({kind}).")
        answers = tuple(
            (_text(item, "experiment", question_id), _text(item, "heading", question_id))
            for item in raw.get("answers") or []
        )
        if bool(answers) == (kind == KIND_UNCOVERED):
            raise EvalSetError(f"{question_id}: uncovered만 정답 절이 없어야 해요.")
        points = tuple(str(point).strip() for point in raw.get("points") or [])
        if not 1 <= len(points) <= 3 or not all(points):
            raise EvalSetError(f"{question_id}: points는 1~3개여야 해요.")

        questions.append(
            EvalQuestion(
                id=question_id,
                kind=kind,
                experiment=_text(raw, "experiment", question_id),
                question=_text(raw, "question", question_id),
                answers=answers,
                points=points,
            )
        )
    return questions


def score_question(ranked: Sequence[Section], answers: Sequence[Section]) -> QuestionScore:
    """검색 결과(순위대로)에서 정답 절의 순위와 정답 실험의 비율을 구한다."""
    wanted = set(answers)
    rank = next((i for i, section in enumerate(ranked, start=1) if section in wanted), None)
    wanted_experiments = {slug for slug, _ in answers}
    same = sum(1 for slug, _ in ranked if slug in wanted_experiments)
    return QuestionScore(rank=rank, experiment_share=same / len(ranked) if ranked else 0.0)


def summarize(scores: Sequence[QuestionScore]) -> Summary:
    """상위 5개만 검색하므로 5위 밖은 순위 역수를 0으로 본다(MRR@5)."""
    count = len(scores)
    if count == 0:
        return Summary(count=0, hit_at_1=0.0, hit_at_5=0.0, mrr=0.0, experiment_share=0.0)
    ranks = [s.rank for s in scores if s.rank is not None and s.rank <= 5]
    return Summary(
        count=count,
        hit_at_1=sum(1 for rank in ranks if rank == 1) / count,
        hit_at_5=len(ranks) / count,
        mrr=sum(1 / rank for rank in ranks) / count,
        experiment_share=sum(s.experiment_share for s in scores) / count,
    )
