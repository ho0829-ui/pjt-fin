"""Learner-facing guidance text for misconception assignments (T3 card, S13 banner).

The card already shows the misconception sentence on its own line, so the guidance
(``Assignment.reason``) never repeats it. It says what to look at in the reproduction
lab instead: the panel steps to follow, or the simulator settings that differ from the
experiment's defaults (content sync stores the full merged config, so it is diffed here).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

CHOSEN_ANSWER_MAX_CHARS = 50
STEP_TITLE_MAX_CHARS = 40
SETTING_VALUE_MAX_CHARS = 20
MAX_GUIDE_STEPS = 3
MAX_GUIDE_SETTINGS = 3

# Setting names as shown on the simulator screens (frontend/src/simulators/*/ui/), in screen
# order. db_index and hash_table have no screen yet: names follow docs/spec/11.
SETTING_LABELS: dict[str, str] = {
    # cpu_scheduler
    "algorithm": "알고리즘",
    "quantum": "타임 퀀텀",
    "context_switch": "문맥 교환 비용",
    # url_journey
    "url": "주소",
    "dns_cached": "DNS 캐시",
    "https": "HTTPS",
    "keep_alive": "Keep-Alive",
    "tls_version": "TLS 버전",
    "rtt_ms": "왕복 지연 RTT(ms)",
    "packet_loss": "패킷 손실률",
    "seed": "손실 시드",
    # db_index
    "rows": "테이블 행 수",
    "index": "인덱스",
    "query": "조회 유형",
    "selectivity": "결과 행 비율",
    "fanout": "노드당 자식 수",
    "rows_per_page": "페이지당 행 수",
    # hash_table
    "capacity": "버킷 수",
    "hash": "해시 함수",
    "collision": "충돌 해결 방식",
    "max_load_factor": "임계 적재율",
}
# List settings are too long to print; only the fact that they changed is mentioned.
LIST_SETTING_LABELS: dict[str, str] = {
    "processes": "프로세스 구성",
    "keys": "키 구성",
}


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


def _changed_settings(config: Mapping[str, Any], base_config: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in config.items()
        if key != "steps" and (key not in base_config or base_config[key] != value)
    }


def _steps_guidance(titles: list[str]) -> str:
    shown_titles = titles[:MAX_GUIDE_STEPS]
    shown = " → ".join(f"「{t}」" for t in shown_titles)
    has_more = len(titles) > MAX_GUIDE_STEPS
    if shown_titles[-1].endswith("단계"):  # avoid "「… 단계」 단계를"
        target = f"{shown} 등을" if has_more else f"{shown}를"
    else:
        target = f"{shown} 등 단계를" if has_more else f"{shown} 단계를"
    return f"과제 실험에서 {target} 차례로 읽으며, 처음 고른 답과 어디가 다른지 확인해 봐요."


def _settings_guidance(changed: Mapping[str, Any]) -> str:
    pairs: list[str] = []
    for key, label in SETTING_LABELS.items():
        formatted = _format_setting_value(changed[key]) if key in changed else None
        if formatted is not None:
            pairs.append(f"{label} {formatted}")
    lists = [label for key, label in LIST_SETTING_LABELS.items() if key in changed]

    if pairs:
        shown = ", ".join(pairs[:MAX_GUIDE_SETTINGS])
        has_more = len(pairs) > MAX_GUIDE_SETTINGS or len(changed) > len(pairs) + len(lists)
        opening = f"{shown}{' 등의' if has_more else ''} 설정으로"
        opening += f" 열리고, {'·'.join(lists)}도 바뀌어요." if lists else " 열려요."
    elif lists:
        opening = f"{'·'.join(lists)}을 바꿔서 열려요."
    else:
        opening = "기본 설정을 바꿔서 열려요."
    return (
        f"과제 실험은 {opening} 시뮬레이터를 돌려 결과 수치가 처음 예상한 것과 같은지 확인해 봐요."
    )


def build_lab_guidance(
    config: Mapping[str, Any] | None,
    base_config: Mapping[str, Any] | None = None,
) -> str:
    """What to look at in the reproduction lab.

    ``config`` is the config the lab opens with (full or override-only); only the settings that
    differ from ``base_config`` (the experiment's defaults) are described.
    """
    applied = config if isinstance(config, Mapping) else {}
    base = base_config if isinstance(base_config, Mapping) else {}
    titles = _step_titles(applied)
    if titles:
        return _steps_guidance(titles)
    changed = _changed_settings(applied, base)
    if changed:
        return _settings_guidance(changed)
    return "과제 실험에서 시뮬레이터를 직접 돌려 보고, 결과가 처음 예상한 것과 같은지 확인해 봐요."


def build_misconception_reason(
    answer: Any,
    config: Mapping[str, Any] | None,
    base_config: Mapping[str, Any] | None = None,
) -> str:
    """Rule-based guidance: the chosen answer + what to check (never the misconception)."""
    label = format_answer_label(answer)
    head = f"퀴즈에서 '{label}' 선택지를 골랐어요." if label else "퀴즈에서 이 문제를 틀렸어요."
    return f"{head} {build_lab_guidance(config, base_config)}"
