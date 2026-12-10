"""Simulator configs: merge an override onto the experiment's base config and validate it
with the type's JSON Schema (``experiment_types.config_schema``).

The merge is shallow — the same rule as the content front matter (``misconceptions[].config``
replaces whole top-level keys, ``services/worker/app/content/validate.py``). Nothing is
saved unless ``validate_config`` returned no errors (06-ai.md §2 ``build_simulator_config``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

MAX_ERRORS = 5
ERROR_MAX_CHARS = 200

# 11-experiment-types.md: `cache_toggle` has no quizzes → no assignments (D45 L6).
ASSIGNABLE_TYPES = frozenset({"cpu_scheduler", "url_journey", "db_index", "hash_table", "panel"})


def merge_config(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    return {**base, **override}


def _path(parts: Any) -> str:
    out = ""
    for part in parts:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "(root)"


def validate_config(schema: Mapping[str, Any], config: Any) -> list[str]:
    """Up to ``MAX_ERRORS`` short messages; ``[]`` = valid. A broken schema is an error too."""
    if not isinstance(config, dict):
        return ["설정은 JSON 객체여야 합니다"]
    cls = validator_for(schema, default=Draft202012Validator)
    try:
        cls.check_schema(schema)
    except SchemaError:
        return ["실험 타입 스키마가 올바르지 않습니다"]
    errors = sorted(cls(schema).iter_errors(config), key=lambda e: list(e.absolute_path))
    return [f"{_path(e.absolute_path)}: {e.message}"[:ERROR_MAX_CHARS] for e in errors[:MAX_ERRORS]]
