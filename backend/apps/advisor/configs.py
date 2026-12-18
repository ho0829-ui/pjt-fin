"""Simulator configuration merge & JSON Schema validation (03-database.md §8, 06-ai.md §2)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

MAX_ERRORS = 5
ERROR_MAX_CHARS = 200

# `cache_toggle` experiments are excluded from advisor assignments (03-database.md §8, 06-ai.md §2).
ASSIGNABLE_EXPERIMENT_TYPES = frozenset(
    {"cpu_scheduler", "url_journey", "db_index", "hash_table", "panel"}
)


def merge_config(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Shallow-merge an override mapping onto the experiment's base config."""
    return {**dict(base), **dict(override)}


def _format_path(parts: Any) -> str:
    out = ""
    for part in parts:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "(root)"


def validate_config(schema: Mapping[str, Any], config: Any) -> list[str]:
    """Validate ``config`` against ``ExperimentType.config_schema``; empty list means valid."""
    if not isinstance(config, dict):
        return ["설정은 JSON 객체여야 합니다."]
    if not isinstance(schema, Mapping):
        return ["실험 타입 스키마가 올바르지 않습니다."]
    validator_cls = validator_for(schema, default=Draft202012Validator)
    try:
        validator_cls.check_schema(schema)
    except SchemaError:
        return ["실험 타입 스키마가 올바르지 않습니다."]
    errors = sorted(
        validator_cls(schema).iter_errors(config),
        key=lambda err: [str(p) for p in err.absolute_path],
    )
    return [
        f"{_format_path(err.absolute_path)}: {err.message}"[:ERROR_MAX_CHARS]
        for err in errors[:MAX_ERRORS]
    ]
