from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.labs.collectors import mediawiki
from apps.labs.collectors.concepts import (
    allocate_unique_slug,
    classify_exclusion,
    clean_summary,
    make_base_slug,
    truncate_summary,
)
from apps.labs.collectors.content import ConceptOverrides
from apps.labs.collectors.graph import build_prerequisite_graph, has_cycle
from apps.labs.collectors.mediawiki import (
    WIKI_USER_AGENT,
    MediaWikiClient,
    MediaWikiError,
    WikiPage,
    _should_skip_subcategory,
)


def _patch_wiki_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        mediawiki,
        "make_http_client",
        lambda: httpx.Client(
            transport=transport,
            headers={"User-Agent": WIKI_USER_AGENT},
            timeout=10.0,
        ),
    )


# --- Unit tests: slug & summary truncation ---------------------------------------------------


def test_slug_generation_and_collision_suffix() -> None:
    assert make_base_slug("ko", 123, "Round-robin scheduling") == "round-robin-scheduling"
    assert make_base_slug("ko", 456, None) == "ko-456"
    # L2: general `+` -> `-plus` and `#` -> `-sharp` rules
    assert make_base_slug("ko", 700, "B+ tree") == "b-plus-tree"
    assert make_base_slug("ko", 701, "B-tree") == "b-tree"
    assert make_base_slug("ko", 702, "R+ tree") == "r-plus-tree"
    assert make_base_slug("ko", 703, "F#") == "f-sharp"
    assert make_base_slug("ko", 704, "Kdb+") == "kdb-plus"
    assert make_base_slug("ko", 789, "C++") == "c-plus-plus"
    assert make_base_slug("ko", 790, "C#") == "c-sharp"

    used = {"deadlock"}
    first = allocate_unique_slug("deadlock", used)
    assert first == "deadlock-2"
    used.add(first)
    assert allocate_unique_slug("deadlock", used) == "deadlock-3"


def test_clean_summary_strips_empty_parens_disambig_and_hanja_dash() -> None:
    raw = (
        "네츠쿠쿠는 P2P (동음이의) 기반 메시 프로토콜이다.\n"
        "CSV ( )는 쉼표(,)로 구분된 형식이다.\n"
        "깊이 우선 탐색( - 優先探索, 영어: depth-first search, DFS)은 그래프 탐색이다.\n"
        "널 종단 문자열(-縱斷文字列, null-terminated string)은 (-1)과 무관하다."
    )
    cleaned = clean_summary(raw)
    assert "(동음이의)" not in cleaned
    assert "( )" not in cleaned
    assert "()" not in cleaned
    assert "( - " not in cleaned
    assert "(-縱" not in cleaned
    assert cleaned == (
        "네츠쿠쿠는 P2P 기반 메시 프로토콜이다.\n"
        "CSV는 쉼표(,)로 구분된 형식이다.\n"
        "깊이 우선 탐색(優先探索, 영어: depth-first search, DFS)은 그래프 탐색이다.\n"
        "널 종단 문자열(縱斷文字列, null-terminated string)은 (-1)과 무관하다."
    )


def test_exclusion_filters_institutions_awards_comparison_and_keeps_valid_cs() -> None:
    long_text = (
        "운영체제와 컴퓨터 과학의 핵심 개념을 설명하는 충분한 길이의 테스트용 도입부 문장입니다. "
        "분류 키워드와 제목 접미 규칙이 정확히 동작하는지 검증하며 최소 요약 길이 기준을 넘깁니다."
    )
    overrides = ConceptOverrides()

    # Institution / society / award / service / law / suffix-only license / non-library book
    for title, cats in [
        ("한국데이터산업진흥원", ("분류:대한민국의 기관",)),
        ("전기전자공학자협회", ("분류:전문 협회",)),
        ("괴델상", ("분류:컴퓨터 과학상",)),
        ("국제 정보 올림피아드", ("분류:프로그래밍 대회",)),
        ("코넷 (서비스)", ("분류:대한민국의 인터넷",)),
        ("설명 요구권", ("분류:정보 법률",)),
        ("자유 라이선스", ("분류:자유 라이선스",)),
        ("컴퓨터 서적", ("분류:컴퓨터 과학 도서",)),
    ]:
        page = WikiPage(pageid=1, title=title, lang="ko", extract=long_text, categories=cats)
        assert classify_exclusion(page, base_slug="x", overrides=overrides) == (
            "person_company_product"
        )

    # Comparison / history / market share / outline titles + suffix-only comparison category
    for title, cats in [
        ("운영 체제 비교", ("분류:운영체제",)),
        ("운영체제의 역사", ("분류:운영체제",)),
        ("운영체제 시장 점유율", ("분류:운영체제",)),
        ("데이터베이스 개요", ("분류:데이터베이스",)),
        ("파일 시스템 대조", ("분류:소프트웨어 비교",)),
    ]:
        page = WikiPage(pageid=2, title=title, lang="ko", extract=long_text, categories=cats)
        assert classify_exclusion(page, base_slug="x", overrides=overrides) == "list_page"

    # M1': valid core CS concepts must NOT be false-positively excluded
    for title, cats in [
        ("가상 메모리", ("분류:가상 메모리", "분류:메모리 관리")),
        ("동적 계획법", ("분류:동적 계획법", "분류:알고리즘")),
        ("퀵 정렬", ("분류:비교 정렬", "분류:정렬 알고리즘")),
        (
            "도커 (소프트웨어)",
            ("분류:아파치 라이선스를 사용하는 소프트웨어", "분류:운영체제 기술"),
        ),
        ("유한 상태 기계", ("분류:유한 상태 기계",)),
        ("REST", ("분류:웹 서비스",)),
        ("카산드라", ("분류:아파치 소프트웨어 재단 프로젝트",)),
        ("메타데이터", ("분류:도서관학",)),
        ("디지털 권리 관리", ("분류:디지털 권리 관리",)),
    ]:
        page = WikiPage(pageid=3, title=title, lang="ko", extract=long_text, categories=cats)
        assert classify_exclusion(page, base_slug="x", overrides=overrides) is None, title


def test_explicit_seed_skips_category_filters_but_keeps_override_and_disambig() -> None:
    long_text = (
        "운영체제와 데이터베이스의 핵심 개념을 설명하는 충분한 길이의 테스트용 도입부 문장입니다. "
        "시드에서 직접 지정한 문서가 분류 키워드 필터를 건너뛰면서도 "
        "최소 요약 길이 기준을 충족하는지 검증합니다."
    )
    overrides = ConceptOverrides(exclude_titles=frozenset({"강제 제외 시드"}))

    # Explicit seed skips category/title keyword filters
    seed_page = WikiPage(
        pageid=10,
        title="MySQL",
        lang="ko",
        extract=long_text,
        categories=("분류:상용 소프트웨어", "분류:기업"),
    )
    assert (
        classify_exclusion(seed_page, base_slug="mysql", overrides=overrides, is_explicit_seed=True)
        is None
    )
    # Without explicit seed flag, same categories would be excluded
    assert (
        classify_exclusion(
            seed_page, base_slug="mysql", overrides=overrides, is_explicit_seed=False
        )
        == "person_company_product"
    )

    # Overrides exclude still wins even for explicit seed
    override_page = WikiPage(
        pageid=11, title="강제 제외 시드", lang="ko", extract=long_text, categories=()
    )
    assert (
        classify_exclusion(
            override_page, base_slug="excluded", overrides=overrides, is_explicit_seed=True
        )
        == "override_exclude"
    )

    # Disambiguation still excluded even for explicit seed
    disambig_page = WikiPage(
        pageid=12,
        title="스택 (동음이의)",
        lang="ko",
        extract=long_text,
        is_disambiguation=True,
    )
    assert (
        classify_exclusion(
            disambig_page, base_slug="stack", overrides=overrides, is_explicit_seed=True
        )
        == "disambiguation"
    )


def test_subcategory_skip_narrowed_for_comparison_and_service() -> None:
    # Nit 2: valid CS subcategories must NOT be skipped
    assert _should_skip_subcategory("ko", "분류:비교 정렬") is False
    assert _should_skip_subcategory("ko", "분류:서비스 지향 아키텍처") is False
    assert _should_skip_subcategory("ko", "분류:네트워크 서비스") is False

    # Non-CS comparison / internet service subcategories ARE skipped
    assert _should_skip_subcategory("ko", "분류:소프트웨어 비교") is True
    assert _should_skip_subcategory("ko", "분류:인터넷 서비스") is True


def test_truncate_summary_at_sentence_boundary() -> None:
    sentence = (
        "운영체제는 컴퓨터 하드웨어 자원을 효율적으로 관리하고 사용자에게 편의성을 제공합니다. "
    )
    long_text = sentence * 30  # > 1,300 chars
    truncated = truncate_summary(long_text, max_chars=1000)
    assert len(truncated) <= 1000
    assert len(truncated) >= 100
    assert truncated.endswith(".")


# --- Unit tests: prerequisite graph ----------------------------------------------------------


def test_graph_max_three_mutual_links_cycles_and_overrides() -> None:
    # `base` is linked by everyone (highest in-degree), then `mid1`, `mid2`, `mid3`, `low`.
    raw_links = {
        "target": {"base", "mid1", "mid2", "mid3", "low"},
        "a": {"base", "b"},
        "b": {"base", "a"},  # mutual with a; a is linked by extra -> a more foundational
        "extra": {"a", "mid1", "mid2", "mid3"},
        # 3-cycle: c1 -> c2 -> c3 -> c1
        "c1": {"c2", "base"},
        "c2": {"c3", "base"},
        "c3": {"c1", "base"},
        "base": set(),
        "mid1": {"base"},
        "mid2": {"base"},
        "mid3": {"base"},
        "low": set(),
    }
    collected = set(raw_links.keys()) - {"base"}
    content = {"base"}

    res = build_prerequisite_graph(
        raw_links,
        collected_slugs=collected,
        content_slugs=content,
        max_prereqs=3,
        overrides_remove=[("target", "mid2")],
        overrides_add=[("target", "low"), ("mid1", "mid2")],
    )

    adj: dict[str, list[str]] = {}
    for c, p in res.edges:
        adj.setdefault(c, []).append(p)

    # Every concept has at most 3 prerequisites
    assert all(len(prereqs) <= 3 for prereqs in adj.values())

    # Mutual link (a, b): `a` has higher in_degree (2 vs 1), so b -> a is kept
    assert res.removed_mutual_edges == 1
    assert "a" in adj.get("b", [])
    assert "b" not in adj.get("a", [])

    # Cycle (c1, c2, c3) pruned -> DAG
    assert res.removed_cycle_edges >= 1
    assert not has_cycle(adj)

    # Overrides applied: (target, mid2) removed, (target, low) and (mid1, mid2) added
    assert "mid2" not in adj.get("target", [])
    assert "low" in adj.get("target", [])
    assert "mid2" in adj.get("mid1", [])


# --- Unit tests: HTTP retries (429 / maxlag) -------------------------------------------------


def test_mediawiki_retry_on_429_then_succeeds() -> None:
    calls = 0
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers.get("User-Agent") == WIKI_USER_AGENT
        qs = parse_qs(request.url.query.decode("utf-8"))
        assert qs.get("maxlag") == ["5"]
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        if calls == 2:
            return httpx.Response(200, json={"error": {"code": "maxlag", "info": "lag"}})
        return httpx.Response(200, json={"query": {"categorymembers": []}})

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": WIKI_USER_AGENT},
        timeout=10.0,
    )
    mw = MediaWikiClient(client=client, sleep=slept.append, max_retries=3, backoff_base=1.0)
    members = mw.fetch_category_members("ko", "운영체제", depth=0)
    assert members == []
    assert calls == 3
    assert slept == [2.0, 2.0]  # Retry-After=2 on attempt 0, backoff 1.0*2**1 on attempt 1


def test_mediawiki_429_exhausts_retries_and_raises() -> None:
    calls = 0
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429)

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": WIKI_USER_AGENT},
        timeout=10.0,
    )
    mw = MediaWikiClient(client=client, sleep=slept.append, max_retries=3, backoff_base=0.5)
    with pytest.raises(MediaWikiError, match="HTTP 429"):
        mw.fetch_category_members("ko", "운영체제", depth=0)
    assert calls == 4  # initial + 3 retries
    assert slept == [0.5, 1.0, 2.0]


# --- End-to-end command tests (mocked HTTP) --------------------------------------------------


def _write_test_yaml(tmp_path: Path) -> tuple[Path, Path, Path]:
    seeds_path = tmp_path / "seeds.yaml"
    seeds_path.write_text(
        """
depth: 0
buildings:
  os:
    ko_categories: [운영체제]
    en_categories: [Operating system technology]
    titles_ko: [프로세스, 교착 상태]
general:
  ko_categories: [컴퓨터 과학]
  en_categories: []
""".strip()
        + "\n",
        encoding="utf-8",
    )

    overrides_path = tmp_path / "overrides.yaml"
    overrides_path.write_text(
        """
exclude:
  titles: [제외 문서]
  slugs: []
content_alias:
  스케줄링 (컴퓨팅): cpu-scheduling
building: {}
prerequisites:
  add: []
  remove: []
""".strip()
        + "\n",
        encoding="utf-8",
    )

    content_dir = tmp_path / "content"
    (content_dir / "os").mkdir(parents=True)
    (content_dir / "os" / "_concepts.yaml").write_text(
        """
- slug: process
  name: 프로세스
  prerequisites: []
- slug: cpu-scheduling
  name: CPU 스케줄링
  prerequisites: [process]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return seeds_path, overrides_path, content_dir


def _build_mock_wiki_handler() -> Callable[[httpx.Request], httpx.Response]:
    long_ko = (
        "교착 상태는 두 개 이상의 작업이 서로 상대방의 작업이 끝나기만을 기다리고 있기 때문에 "
        "결과적으로 아무것도 완료되지 못하는 상태를 가리키는 운영체제의 핵심 개념입니다. "
        "상호 배제, 점유 대기, 비선점, 순환 대기의 네 가지 조건이 동시에 성립할 때 발생합니다."
    )
    long_ko_no_en = (
        "한국어 전용 개념 문서는 영어 위키백과 대응 문서가 없는 경우에도 페이지 식별자를 이용해 "
        "안정적으로 고유 슬러그를 생성하고 요약과 출처 라이선스를 함께 저장하기 위한 "
        "충분한 길이의 테스트용 개념 설명 문장입니다."
    )
    long_ko_collide_1 = (
        "첫 번째 충돌 테스트 개념은 동일한 영어 대응 제목을 가진 서로 다른 문서가 있을 때 "
        "두 번째 문서에 숫자 접미사가 붙는지 검증하기 위해 충분히 긴 설명을 포함하고 있으며 "
        "운영체제와 컴퓨터 과학 전반에서 활용됩니다."
    )
    long_ko_collide_2 = (
        "두 번째 충돌 테스트 개념은 동일한 영어 대응 제목이 반복될 때 기존 슬러그와 겹치지 않고 "
        "접미사 -2가 안정적으로 부여되는지 검증하기 위해 충분히 긴 설명을 포함하고 있으며 "
        "자료구조와 알고리즘 학습에 활용됩니다."
    )
    long_en = (
        "Virtual memory is a memory management technique that provides an idealized abstraction "
        "of the storage resources that are actually available on a given machine, creating the "
        "illusion to users of a very large main memory."
    )

    ko_pages: dict[str, dict[str, Any]] = {
        "프로세스": {
            "pageid": 100,
            "ns": 0,
            "title": "프로세스",
            "extract": long_ko,
            "categories": [{"title": "분류:운영체제"}],
            "langlinks": [{"lang": "en", "title": "Process (computing)"}],
            "fullurl": "https://ko.wikipedia.org/wiki/%ED%94%84%EB%A1%9C%EC%84%B8%EC%8A%A4",
        },
        "스케줄링 (컴퓨팅)": {
            "pageid": 110,
            "ns": 0,
            "title": "스케줄링 (컴퓨팅)",
            "extract": long_ko,
            "categories": [{"title": "분류:운영체제"}],
            "langlinks": [{"lang": "en", "title": "Scheduling (computing)"}],
            "fullurl": "https://ko.wikipedia.org/wiki/Scheduling",
        },
        "교착 상태": {
            "pageid": 101,
            "ns": 0,
            "title": "교착 상태",
            "extract": long_ko,
            "categories": [{"title": "분류:운영체제"}],
            "langlinks": [{"lang": "en", "title": "Deadlock"}],
            "fullurl": "https://ko.wikipedia.org/wiki/%EA%B5%90%EC%B0%A9_%EC%83%81%ED%83%9C",
        },
        "한국어 전용 개념": {
            "pageid": 102,
            "ns": 0,
            "title": "한국어 전용 개념",
            "extract": long_ko_no_en,
            "categories": [{"title": "분류:운영체제"}],
            "fullurl": "https://ko.wikipedia.org/wiki/%ED%95%9C%EA%B5%AD%EC%96%B4",
        },
        "충돌 개념 하나": {
            "pageid": 103,
            "ns": 0,
            "title": "충돌 개념 하나",
            "extract": long_ko_collide_1,
            "categories": [{"title": "분류:컴퓨터 과학"}],
            "langlinks": [{"lang": "en", "title": "Same Topic"}],
            "fullurl": "https://ko.wikipedia.org/wiki/Same1",
        },
        "충돌 개념 둘": {
            "pageid": 104,
            "ns": 0,
            "title": "충돌 개념 둘",
            "extract": long_ko_collide_2,
            "categories": [{"title": "분류:컴퓨터 과학"}],
            "langlinks": [{"lang": "en", "title": "Same Topic"}],
            "fullurl": "https://ko.wikipedia.org/wiki/Same2",
        },
        "동음이의 (동음이의)": {
            "pageid": 105,
            "ns": 0,
            "title": "동음이의 (동음이의)",
            "extract": long_ko,
            "pageprops": {"disambiguation": ""},
            "categories": [{"title": "분류:동음이의어 문서"}],
            "fullurl": "https://ko.wikipedia.org/wiki/Disambig",
        },
        "알고리즘 목록": {
            "pageid": 106,
            "ns": 0,
            "title": "알고리즘 목록",
            "extract": long_ko,
            "categories": [{"title": "분류:컴퓨터 과학 목록"}],
            "fullurl": "https://ko.wikipedia.org/wiki/ListPage",
        },
        "짧은 문서": {
            "pageid": 107,
            "ns": 0,
            "title": "짧은 문서",
            "extract": "너무 짧은 요약.",
            "categories": [{"title": "분류:컴퓨터 과학"}],
            "fullurl": "https://ko.wikipedia.org/wiki/ShortPage",
        },
        "앨런 튜링": {
            "pageid": 108,
            "ns": 0,
            "title": "앨런 튜링",
            "extract": long_ko,
            "categories": [{"title": "분류:1912년 태어남"}, {"title": "분류:컴퓨터 과학자"}],
            "fullurl": "https://ko.wikipedia.org/wiki/AlanTuring",
        },
        "제외 문서": {
            "pageid": 109,
            "ns": 0,
            "title": "제외 문서",
            "extract": long_ko,
            "categories": [{"title": "분류:컴퓨터 과학"}],
            "fullurl": "https://ko.wikipedia.org/wiki/Excluded",
        },
    }

    en_pages: dict[str, dict[str, Any]] = {
        "Deadlock": {
            "pageid": 201,
            "ns": 0,
            "title": "Deadlock",
            "extract": long_en,
            "categories": [{"title": "Category:Operating system technology"}],
            "fullurl": "https://en.wikipedia.org/wiki/Deadlock",
        },
        "Virtual memory": {
            "pageid": 202,
            "ns": 0,
            "title": "Virtual memory",
            "extract": long_en,
            "categories": [{"title": "Category:Operating system technology"}],
            "fullurl": "https://en.wikipedia.org/wiki/Virtual_memory",
        },
    }

    ko_links: dict[str, list[dict[str, Any]]] = {
        "교착 상태": [
            {"ns": 0, "title": "프로세스", "exists": True},
            {"ns": 0, "title": "스케줄링 (컴퓨팅)", "exists": True},
            {"ns": 0, "title": "한국어 전용 개념", "exists": True},
        ],
        "한국어 전용 개념": [{"ns": 0, "title": "프로세스", "exists": True}],
        "충돌 개념 하나": [],
        "충돌 개념 둘": [],
    }
    en_links: dict[str, list[dict[str, Any]]] = {
        "Virtual memory": [{"ns": 0, "title": "Deadlock", "exists": True}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        qs = parse_qs(request.url.query.decode("utf-8"))
        action = qs.get("action", [""])[0]
        is_ko = request.url.host == "ko.wikipedia.org"

        if action == "query" and qs.get("list") == ["categorymembers"]:
            cmtitle = qs["cmtitle"][0]
            if is_ko and cmtitle == "분류:운영체제":
                titles = [
                    "교착 상태",
                    "스케줄링 (컴퓨팅)",
                    "한국어 전용 개념",
                    "동음이의 (동음이의)",
                ]
            elif is_ko and cmtitle == "분류:컴퓨터 과학":
                titles = [
                    "충돌 개념 하나",
                    "충돌 개념 둘",
                    "알고리즘 목록",
                    "짧은 문서",
                    "앨런 튜링",
                    "제외 문서",
                ]
            elif not is_ko and cmtitle == "Category:Operating system technology":
                titles = ["Deadlock", "Virtual memory"]
            else:
                titles = []
            return httpx.Response(
                200,
                json={
                    "query": {
                        "categorymembers": [
                            {"ns": 0, "title": t, "pageid": i + 1} for i, t in enumerate(titles)
                        ]
                    }
                },
            )

        if action == "query" and "titles" in qs:
            requested = qs["titles"][0].split("|")
            store = ko_pages if is_ko else en_pages
            pages = [store[t] if t in store else {"title": t, "missing": True} for t in requested]
            return httpx.Response(200, json={"query": {"pages": pages}})

        if action == "parse":
            page = qs["page"][0]
            links_store = ko_links if is_ko else en_links
            return httpx.Response(200, json={"parse": {"links": links_store.get(page, [])}})

        raise AssertionError(f"Unexpected request: {request.url}")

    return handler


def test_collect_concepts_command_filtering_fallback_and_byte_determinism(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds_path, overrides_path, content_dir = _write_test_yaml(tmp_path)
    _patch_wiki_transport(monkeypatch, _build_mock_wiki_handler())

    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"

    for out_dir in (out_a, out_b):
        call_command(
            "collect_concepts",
            target=5,
            min_concepts=5,
            seeds=str(seeds_path),
            overrides=str(overrides_path),
            content_dir=str(content_dir),
            out=str(out_dir),
            delay=0.0,
            fetched_at="2026-12-18T00:00:00Z",
        )

    # Byte-for-byte determinism across repeated runs
    assert (out_a / "concepts.json").read_bytes() == (out_b / "concepts.json").read_bytes()
    assert (out_a / "concept_links.json").read_bytes() == (
        out_b / "concept_links.json"
    ).read_bytes()

    concepts_data = json.loads((out_a / "concepts.json").read_text(encoding="utf-8"))
    links_data = json.loads((out_a / "concept_links.json").read_text(encoding="utf-8"))

    concept_entries = [item for item in concepts_data if item["model"] == "labs.concept"]
    source_entries = [item for item in concepts_data if item["model"] == "labs.conceptsource"]

    slugs = {item["fields"]["slug"] for item in concept_entries}
    # Expected 5 concepts: deadlock, ko-102, same-topic, same-topic-2, virtual-memory
    # Excludes: process (content), Deadlock (duplicate_of_ko), disambig/list/short/person/override
    assert slugs == {"deadlock", "ko-102", "same-topic", "same-topic-2", "virtual-memory"}
    assert "process" not in slugs
    assert "scheduling-computing" not in slugs
    assert "cpu-scheduling" not in slugs

    # Timestamps present on all records
    for item in concepts_data + links_data:
        assert item["fields"]["created_at"] == "2026-12-18T00:00:00Z"
        assert item["fields"]["updated_at"] == "2026-12-18T00:00:00Z"
        assert "pk" not in item

    # Languages & licenses
    sources_by_slug = {item["fields"]["concept"][0]: item["fields"] for item in source_entries}
    assert sources_by_slug["deadlock"]["language"] == "ko"
    assert sources_by_slug["virtual-memory"]["language"] == "en"
    assert all(s["license"] == "CC BY-SA 4.0" for s in sources_by_slug.values())

    # Prerequisite link to content `process` and English link to Korean `deadlock`
    edges = {
        (item["fields"]["concept"][0], item["fields"]["prerequisite"][0]) for item in links_data
    }
    assert ("deadlock", "process") in edges
    assert ("deadlock", "cpu-scheduling") in edges
    assert ("virtual-memory", "deadlock") in edges


def test_collect_concepts_fails_below_min_without_writing_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds_path, overrides_path, content_dir = _write_test_yaml(tmp_path)
    _patch_wiki_transport(monkeypatch, _build_mock_wiki_handler())
    out_dir = tmp_path / "out_fail"

    with pytest.raises(CommandError, match="below required minimum"):
        call_command(
            "collect_concepts",
            target=10,
            min_concepts=10,
            seeds=str(seeds_path),
            overrides=str(overrides_path),
            content_dir=str(content_dir),
            out=str(out_dir),
            delay=0.0,
        )

    assert not (out_dir / "concepts.json").exists()
    assert not (out_dir / "concept_links.json").exists()


def test_collect_concepts_dry_run_writes_no_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds_path, overrides_path, content_dir = _write_test_yaml(tmp_path)
    _patch_wiki_transport(monkeypatch, _build_mock_wiki_handler())
    out_dir = tmp_path / "out_dry"

    call_command(
        "collect_concepts",
        target=5,
        min_concepts=5,
        seeds=str(seeds_path),
        overrides=str(overrides_path),
        content_dir=str(content_dir),
        out=str(out_dir),
        delay=0.0,
        dry_run=True,
    )

    assert not out_dir.exists()


def test_collect_concepts_explicit_seed_bypasses_category_filter_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds_path = tmp_path / "seeds.yaml"
    seeds_path.write_text(
        """
depth: 0
buildings:
  db:
    ko_categories: [데이터베이스]
    titles_ko: [시드별칭]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    overrides_path = tmp_path / "overrides.yaml"
    overrides_path.write_text("exclude: {titles: [], slugs: []}\n", encoding="utf-8")
    content_dir = tmp_path / "content"
    content_dir.mkdir()

    long_summary = (
        "MySQL은 전 세계적으로 가장 널리 쓰이는 오픈소스 관계형 데이터베이스 관리 시스템으로 "
        "SQL 표준과 트랜잭션, 인덱싱 등 데이터베이스 핵심 개념을 학습하는 데 대표적으로 활용됩니다."
    )

    def handler(request: httpx.Request) -> httpx.Response:
        qs = parse_qs(request.url.query.decode("utf-8"))
        action = qs.get("action", [""])[0]
        if action == "query" and qs.get("list") == ["categorymembers"]:
            return httpx.Response(
                200,
                json={
                    "query": {"categorymembers": [{"ns": 0, "title": "일반상용제품", "pageid": 2}]}
                },
            )
        if action == "query" and "titles" in qs:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "redirects": [{"from": "시드별칭", "to": "MySQL"}],
                        "pages": [
                            {
                                "pageid": 1,
                                "ns": 0,
                                "title": "MySQL",
                                "extract": long_summary,
                                "categories": [{"title": "분류:상용 소프트웨어"}],
                                "langlinks": [{"lang": "en", "title": "MySQL"}],
                                "fullurl": "https://ko.wikipedia.org/wiki/MySQL",
                            },
                            {
                                "pageid": 2,
                                "ns": 0,
                                "title": "일반상용제품",
                                "extract": long_summary,
                                "categories": [{"title": "분류:상용 소프트웨어"}],
                                "langlinks": [{"lang": "en", "title": "Commercial Tool"}],
                                "fullurl": "https://ko.wikipedia.org/wiki/Commercial",
                            },
                        ],
                    }
                },
            )
        if action == "parse":
            return httpx.Response(200, json={"parse": {"links": []}})
        raise AssertionError(f"Unexpected request: {request.url}")

    _patch_wiki_transport(monkeypatch, handler)
    out_dir = tmp_path / "out_seed"
    call_command(
        "collect_concepts",
        target=5,
        min_concepts=1,
        seeds=str(seeds_path),
        overrides=str(overrides_path),
        content_dir=str(content_dir),
        out=str(out_dir),
        delay=0.0,
        fetched_at="2026-12-18T00:00:00Z",
    )

    records = json.loads((out_dir / "concepts.json").read_text(encoding="utf-8"))
    slugs = {r["fields"]["slug"] for r in records if r["model"] == "labs.concept"}
    # Seed-specified (even via redirect!) kept; category-discovered commercial product excluded
    assert slugs == {"mysql"}
