"""Rule-based advisor (``LLM_MODE=mock``, 06-ai.md §0): no LLM call, 0 tokens.

Misconception estimate for a wrong answer:
1. the question's ``misconception`` (``questions.misconception`` = ``misconceptions[].id``);
   if the user already has it ``assigned`` → ``duplicate``
2. else the first of the experiment's ``misconceptions`` (front matter order) the user does
   not have ``assigned``; all assigned → ``duplicate``; none at all → nothing to do

The simulator config is that misconception's ``config`` — the content sync already stored
it merged onto the base config (03-database.md §2) — and is validated again before saving.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from app.advisor.repository import Misconception, QuestionContext

CHOSEN_MAX_CHARS = 50

PickStatus = Literal["ok", "duplicate", "none"]


@dataclass(frozen=True, slots=True)
class Pick:
    status: PickStatus
    misconception: Misconception | None = None
    linked: bool = False


def pick_misconception(ctx: QuestionContext, assigned: set[str]) -> Pick:
    linked = ctx.find(ctx.misconception_id)
    if linked is not None:
        if linked.id in assigned:
            return Pick("duplicate", linked, linked=True)
        return Pick("ok", linked, linked=True)
    for item in ctx.misconceptions:
        if item.id not in assigned:
            return Pick("ok", item)
    return Pick("duplicate" if ctx.misconceptions else "none")


def answer_label(answer: Any) -> str | None:
    if isinstance(answer, bool):
        return "O" if answer else "X"
    if isinstance(answer, str) and answer.strip():
        text = " ".join(answer.split())
        return text[:CHOSEN_MAX_CHARS] + ("…" if len(text) > CHOSEN_MAX_CHARS else "")
    return None


def misconception_reason(question_key: str, chosen: Any, misconception: Misconception) -> str:
    label = answer_label(chosen)
    if label:
        head = f"{question_key}에서 '{label}'을(를) 골랐어요."
    else:
        head = f"{question_key}를 틀렸어요."
    return (
        f"{head} '{misconception.text}'라고 생각했다면, 이 설정으로 시뮬레이터를 직접 "
        "돌려 보며 정말 그런지 확인해 봐요."
    )


def review_reason(concept_name: str) -> str:
    return f"오늘은 '{concept_name}' 복습 차례예요. 실험을 다시 돌려 보고 확인 문제를 풀어 봐요."
