from __future__ import annotations

import pytest

from apps.library.snippet import make_snippet

FILLER = "앞 문장이 이어진다. " * 30


def test_short_text_is_returned_as_is() -> None:
    assert make_snippet("짧은 글", "없는말") == "짧은 글"
    assert make_snippet("가" * 200, "가") == "가" * 200


def test_match_near_the_start_keeps_the_beginning() -> None:
    snippet = make_snippet("라운드 로빈은 " + FILLER, "라운드 로빈")
    assert snippet.startswith("라운드 로빈은 앞")
    assert snippet.endswith("…")
    assert len(snippet) <= 200


@pytest.mark.parametrize("query", ["Page Fault", "page   없는말 fault", "FAULT가 page"])
def test_match_far_away_moves_the_window(query: str) -> None:
    snippet = make_snippet(FILLER + "그래서 page fault 처리가 필요하다. " + FILLER, query)
    assert "page fault" in snippet
    assert snippet.startswith("…")
    assert snippet.endswith("…")
    assert len(snippet) <= 200


def test_match_at_the_end_fills_the_window() -> None:
    snippet = make_snippet(FILLER + "마지막은 교착 상태", "교착 상태")
    assert snippet.startswith("…")
    assert snippet.endswith("교착 상태")
    assert 150 < len(snippet) <= 200


@pytest.mark.parametrize("query", ["스케쥴링", ".*", "(", "\\"])
def test_unmatched_query_shows_the_beginning(query: str) -> None:
    assert make_snippet("나" * 300, query) == "나" * 199 + "…"


def test_length_limit_holds_wherever_the_match_is() -> None:
    for before in range(0, 400, 7):
        snippet = make_snippet("가" * before + " 검색어 " + "나" * 300, "검색어")
        assert len(snippet) <= 200
        assert "검색어" in snippet
