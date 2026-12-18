"""``simulator_state`` attachment validation (11-experiment-types.md "공통 규칙", 04-api §2).

Shape: ``{"type": "<type_key>", "config": {...}, "t": <tick>, ...type-specific progress}``
(panel uses ``step``), JSON-serializable, at most 4KB.

This is the lounge copy of the rule the assistant (F-TA stage 2) also needs; it is a
candidate to move to ``apps.common`` when F-TA stage 2 lands (D63). Per-type JSON Schema
validation of ``config`` is deferred until ``labs.ExperimentType.config_schema`` exists
(F-LAB) — the schema files under ``docs/`` are not shipped in the backend image.
"""

from __future__ import annotations

import json
from typing import Any

SIMULATOR_STATE_MAX_BYTES = 4096

# docs/openapi/schemas/experiment-types/*.json — keep in sync with the type registry.
EXPERIMENT_TYPE_KEYS: frozenset[str] = frozenset(
    {"cpu_scheduler", "url_journey", "db_index", "hash_table", "panel", "cache_toggle"}
)


def simulator_state_size(value: Any) -> int:
    """UTF-8 byte length of the compact JSON encoding."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _contains_nul(value: Any) -> bool:
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                return True
        elif isinstance(item, dict):
            for key, val in item.items():
                if isinstance(key, str) and "\x00" in key:
                    return True
                stack.append(val)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return False


def validate_simulator_state(value: Any) -> list[str]:
    """Return a list of Korean error messages (empty when valid). ``None`` is valid."""
    if value is None:
        return []
    if not isinstance(value, dict):
        return ["시뮬레이터 상태는 객체여야 해요."]
    try:
        size = simulator_state_size(value)
    except (TypeError, ValueError):
        return ["시뮬레이터 상태를 JSON으로 저장할 수 없어요."]

    errors: list[str] = []
    if size > SIMULATOR_STATE_MAX_BYTES:
        errors.append(f"시뮬레이터 상태는 {SIMULATOR_STATE_MAX_BYTES}바이트 이하여야 해요.")
    if _contains_nul(value):
        errors.append("시뮬레이터 상태에 NUL 문자를 쓸 수 없어요.")

    type_key = value.get("type")
    if not isinstance(type_key, str) or not type_key:
        errors.append("시뮬레이터 상태에 type이 필요해요.")
    elif type_key not in EXPERIMENT_TYPE_KEYS:
        errors.append("알 수 없는 실험 타입이에요.")

    if "config" in value and not isinstance(value["config"], dict):
        errors.append("config는 객체여야 해요.")
    for tick_field in ("t", "step"):
        if tick_field in value:
            tick = value[tick_field]
            if isinstance(tick, bool) or not isinstance(tick, int) or tick < 0:
                errors.append(f"{tick_field}는 0 이상의 정수여야 해요.")
    return errors
