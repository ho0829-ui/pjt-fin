"""Learner-facing guidance text for misconception assignments (T3 card, S13 banner).

The card already shows the misconception sentence on its own line, so the guidance
(``Assignment.reason``) never repeats it. It says what to look at in the reproduction
lab instead: the panel steps to follow, or the simulator settings the lab opens with.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

CHOSEN_ANSWER_MAX_CHARS = 50
STEP_TITLE_MAX_CHARS = 40
SETTING_VALUE_MAX_CHARS = 20
MAX_GUIDE_STEPS = 3
MAX_GUIDE_SETTINGS = 3


def _squash(text: str, max_chars: int) -> str:
    normalized = " ".join(text.split())
    if len(normalized) > max_chars:
        return normalized[:max_chars] + "…"
    return normalized


def format_answer_label(answer: Any) -> str | None:
    if isinstance(answer, bool):
        return "O" if answer else "X"
    if isinstance(answer, str) and answer.strip():
        return _squash(answer, CHOSEN_ANSWER_MAX_CHARS)
    return None


def _step_titles(config: Mapping[str, Any]) -> list[str]:
    steps = config.get("steps")
    if not isinstance(steps, list):
        return []
    titles: list[str] = []
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        title = step.get("title")
        if isinstance(title, str) and title.strip():
            titles.append(_squash(title, STEP_TITLE_MAX_CHARS))
    return titles


def _format_setting_value(value: Any) -> str | None:
    if isinstance(value, bool):
        return "켬" if value else "끔"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str) and value.strip():
        return _squash(value, SETTING_VALUE_MAX_CHARS)
    return None


def _settings(config: Mapping[str, Any]) -> list[str]:
    # Sorted: JSONB does not keep the content file's key order.
    pairs: list[str] = []
    for key in sorted(k for k in config if isinstance(k, str) and k != "steps"):
        formatted = _format_setting_value(config[key])
        if formatted is not None:
            pairs.append(f"{key} {formatted}")
    return pairs


def build_lab_guidance(config_override: Mapping[str, Any] | None) -> str:
    """What to look at in the reproduction lab, derived from the applied config override."""
    override = config_override if isinstance(config_override, Mapping) else {}
    titles = _step_titles(override)
    if titles:
        shown = " → ".join(f"「{t}」" for t in titles[:MAX_GUIDE_STEPS])
        more = " 등" if len(titles) > MAX_GUIDE_STEPS else ""
        return (
            f"과제 실험에서 {shown}{more} 단계를 차례로 읽으며, "
            "처음 고른 답과 어디가 다른지 확인해 봐요."
        )
    pairs = _settings(override)
    if pairs:
        shown = ", ".join(pairs[:MAX_GUIDE_SETTINGS])
        more = " 등" if len(pairs) > MAX_GUIDE_SETTINGS else ""
        return (
            f"과제 실험은 {shown}{more}(으)로 맞춰 열려요. 시뮬레이터를 돌려 결과 수치가 "
            "처음 예상한 것과 같은지 확인해 봐요."
        )
    return "과제 실험에서 시뮬레이터를 직접 돌려 보고, 결과가 처음 예상한 것과 같은지 확인해 봐요."


def build_misconception_reason(answer: Any, config_override: Mapping[str, Any] | None) -> str:
    """Rule-based assignment guidance: the chosen answer + what to check (never the misconception)."""
    label = format_answer_label(answer)
    head = f"퀴즈에서 '{label}'을(를) 골랐어요." if label else "퀴즈에서 이 문제를 틀렸어요."
    return f"{head} {build_lab_guidance(config_override)}"
