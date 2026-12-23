"""검색 결과에 보여 줄 짧은 발췌."""

from __future__ import annotations

import re

SNIPPET_LENGTH = 200
# 검색어 앞에 남겨 둘 문맥 길이
_LEAD_CHARS = 50
_ELLIPSIS = "…"


def make_snippet(text: str, query: str, length: int = SNIPPET_LENGTH) -> str:
    """한 줄 글자 `text`에서 검색어가 있는 곳 둘레를 `length`자 이하로 자른다.

    검색어를 못 찾으면(오타·뜻으로 찾은 결과) 앞부분을 준다. 잘린 쪽에는 `…`를 붙인다.
    """
    if len(text) <= length:
        return text

    start = 0
    found = _find(text, query)
    if found is not None and found[1] > length - len(_ELLIPSIS):
        start = min(max(0, found[0] - _LEAD_CHARS), len(text) - length + len(_ELLIPSIS))
        space = text.find(" ", start, found[0])
        if space != -1:
            start = space + 1

    prefix = _ELLIPSIS if start else ""
    end = start + length - len(prefix)
    if end >= len(text):
        return prefix + text[start:]
    return prefix + text[start : end - len(_ELLIPSIS)].rstrip() + _ELLIPSIS


def _find(text: str, query: str) -> tuple[int, int] | None:
    """검색어 전체를 먼저 찾고, 없으면 두 글자 이상인 낱말을 긴 것부터 찾는다."""
    words = sorted((w for w in query.split() if len(w) > 1), key=len, reverse=True)
    for term in (query, *words):
        match = re.search(re.escape(term), text, re.IGNORECASE)
        if match is not None:
            return match.span()
    return None
