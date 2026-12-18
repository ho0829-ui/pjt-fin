from __future__ import annotations

import re
from typing import Any

from apps.common.exceptions import ValidationFailed

# Matches Django's <slug> URL converter: ASCII letters, numbers, underscores, and hyphens.
SLUG_QUERY_RE = re.compile(r"^[-a-zA-Z0-9_]+$")


def parse_slug_query_param(
    query_params: Any,
    field_name: str,
    *,
    label: str = "slug",
) -> str | None:
    """Validate an optional single-valued slug query parameter.

    Returns ``None`` when the parameter is absent. Raises 400 ``ValidationFailed`` when
    repeated, empty, or containing characters outside ``[-a-zA-Z0-9_]`` (including NUL).
    """
    if field_name not in query_params:
        return None
    values = (
        query_params.getlist(field_name)
        if hasattr(query_params, "getlist")
        else [query_params[field_name]]
    )
    if len(values) != 1:
        raise ValidationFailed(details={field_name: [f"유효한 {label}을(를) 입력해 주세요."]})
    raw = str(values[0])
    if not raw or SLUG_QUERY_RE.fullmatch(raw) is None:
        raise ValidationFailed(details={field_name: [f"유효한 {label}을(를) 입력해 주세요."]})
    return raw
