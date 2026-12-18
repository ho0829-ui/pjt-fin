from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from apps.labs.collectors.content import (
    ConceptOverrides,
    ConceptSeeds,
    ContentConcept,
    normalize_title,
)
from apps.labs.collectors.fixtures import (
    ConceptRecord,
    ConceptSourceRecord,
    default_fetched_at,
    earliest_source_timestamps,
    serialize_concepts_fixture,
    serialize_links_fixture,
)
from apps.labs.collectors.graph import GraphResult, build_prerequisite_graph
from apps.labs.collectors.mediawiki import PAGE_BATCH_SIZE, MediaWikiClient, WikiPage

CC_BY_SA_4 = "CC BY-SA 4.0"
DEFAULT_TARGET_CONCEPTS = 520
DEFAULT_MIN_CONCEPTS = 500
DEFAULT_MIN_SUMMARY_CHARS = 100
DEFAULT_MAX_SUMMARY_CHARS = 1000
DEFAULT_MAX_PREREQS = 3

_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_DISAMBIG_PARENS_RE = re.compile(r"\s*\(동음이의\)")
_EMPTY_PARENS_RE = re.compile(r"\s*\(\s*\)")
# Strip hanja-reading removal artifacts like `( - 優先探索, ...)` or `(-縱斷文字列, ...)`
# without touching normal punctuation/math parens like `(,)` or `(-1)`.
_HANJA_DASH_PARENS_RE = re.compile(
    r"\(\s*-\s*(?=[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])|\(\s+-\s+"
)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t]+([,.;:!?])")
_SENTENCE_END_RE = re.compile(r"[.!?。](?=\s|$)")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")

_LIST_SUFFIXES_KO = (
    "목록",
    "목록)",
    "비교",
    "비교)",
    "의 역사",
    "의 역사)",
    "시장 점유율",
    "시장 점유율)",
    "개요",
    "개요)",
)
_LIST_PREFIXES_EN = (
    "list of ",
    "index of ",
    "outline of ",
    "glossary of ",
    "comparison of ",
    "history of ",
    "usage share of ",
    "market share of ",
)
_AWARD_SAFE_SUFFIXES_KO = ("영상", "현상", "대상", "위상", "추상", "형상", "가상", "이상", "정상")
_PERSON_COMPANY_PRODUCT_KO = (
    "태어남",
    "죽음",
    "살아있는 사람",
    "년 출생",
    "년 사망",
    "인물",
    "컴퓨터 과학자",
    "프로그래머",
    "기업",
    "회사",
    "주식회사",
    "협회",
    "연구소",
    "학회",
    "협의회",
    "위원회",
    "단체",
    "기관",
    "대회",
    "올림피아드",
    "시상식",
    "학술상",
    "과학상",
    "수상",
    "학술 대회",
    "콘퍼런스",
    "심포지엄",
    "브랜드",
    "제조사",
    "비디오 게임",
    "웹사이트",
    "인터넷 서비스",
    "온라인 서비스",
    "모바일 앱",
    "스마트폰",
    "휴대 전화",
    "소셜 네트워크 서비스",
    "상용 소프트웨어",
    "독점 소프트웨어",
    "마이크로소프트의 제품",
    "애플의 제품",
    "구글의 제품",
    "안드로이드 기반",
    "리눅스 배포판",
    "대학교",
    "잡지",
    "저널",
    "서적",
    "법률",
    "법학",
    "저작권",
    "체스",
    "마케팅",
    "방공",
    "카메라",
    "출시된 소프트웨어",
    "도입된 소프트웨어",
)
_PERSON_COMPANY_PRODUCT_EN = (
    "living people",
    "births",
    "deaths",
    "computer scientists",
    "programmers",
    "companies",
    "corporations",
    "associations",
    "institutes",
    "societies",
    "organizations",
    "awards",
    "prizes",
    "competitions",
    "conferences",
    "symposia",
    "brands",
    "video games",
    "websites",
    "online services",
    "mobile apps",
    "proprietary software",
    "commercial software",
    "software companies",
    "technology companies",
    "linux distributions",
    "android (operating system)",
    "universities",
    "books",
    "law",
    "chess",
    "marketing",
    "military",
    "products introduced",
)


class InsufficientConceptsError(RuntimeError):
    """Raised when fewer than `min_concepts` valid concepts are collected."""


@dataclass
class CollectionStats:
    total_collected: int = 0
    ko_count: int = 0
    en_count: int = 0
    by_building: dict[str, int] = field(default_factory=dict)
    excluded_by_reason: dict[str, int] = field(default_factory=dict)
    skipped_content_concepts: int = 0
    prerequisite_edges: int = 0
    removed_mutual_edges: int = 0
    removed_cycle_edges: int = 0
    api_requests: int = 0


@dataclass
class CollectionResult:
    concepts: list[ConceptRecord]
    sources: list[ConceptSourceRecord]
    graph: GraphResult
    stats: CollectionStats
    fetched_at: str
    content_adjacent_slugs: list[str]
    concepts_fixture: list[dict[str, Any]]
    links_fixture: list[dict[str, Any]]


def clean_summary(text: str) -> str:
    """Normalize whitespace and strip template artifacts like `( )`, `(동음이의)`, `( - 漢字`."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned_lines: list[str] = []
    for raw_line in normalized.split("\n"):
        line = _DISAMBIG_PARENS_RE.sub("", raw_line)
        line = _EMPTY_PARENS_RE.sub("", line)
        line = _HANJA_DASH_PARENS_RE.sub("(", line)
        line = _MULTI_SPACE_RE.sub(" ", line)
        line = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", line)
        cleaned_lines.append(line.strip())
    joined = "\n".join(cleaned_lines)
    return _MULTI_NEWLINE_RE.sub("\n\n", joined).strip()


def truncate_summary(text: str, max_chars: int = DEFAULT_MAX_SUMMARY_CHARS) -> str:
    """Truncate text to at most `max_chars`, cutting cleanly at a sentence boundary."""
    cleaned = clean_summary(text)
    if len(cleaned) <= max_chars:
        return cleaned

    window = cleaned[:max_chars]
    sentence_ends = [m.end() for m in _SENTENCE_END_RE.finditer(window)]
    valid_ends = [pos for pos in sentence_ends if pos >= 100]
    if valid_ends:
        return window[: valid_ends[-1]].rstrip()

    # Fallback: cut at last whitespace boundary if sentence punctuation is absent.
    ws_pos = window.rfind(" ")
    if ws_pos >= 100:
        return window[:ws_pos].rstrip()
    return window.rstrip()


def slugify_en_title(en_title: str, max_length: int = 100) -> str:
    """Convert an English Wikipedia title to an ASCII lowercase hyphenated slug.

    Applies general `+` -> `-plus` and `#` -> `-sharp` replacements so titles like
    `B+ tree`, `R+ tree`, `C++`, `C#`, `F#`, and `Kdb+` preserve meaning (L2).
    """
    text = unicodedata.normalize("NFKD", en_title)
    text = text.replace("+", "-plus-").replace("#", "-sharp-")
    ascii_text = text.encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_SLUG_RE.sub("-", ascii_text).strip("-")
    if len(slug) > max_length:
        cut = slug[:max_length]
        if "-" in cut:
            head = cut.rsplit("-", 1)[0]
            if len(head) >= 20:
                cut = head
        slug = cut.rstrip("-")
    return slug


def make_base_slug(lang: str, pageid: int, en_title: str | None) -> str:
    """Build the base slug from English title when available, else `<lang>-<pageid>`."""
    if en_title:
        slug = slugify_en_title(en_title)
        if slug:
            return slug
    return f"{lang}-{pageid}"


def allocate_unique_slug(base_slug: str, used_slugs: set[str], max_length: int = 150) -> str:
    """Return `base_slug` if free, otherwise append `-2`, `-3`, ... until unique."""
    candidate = base_slug[:max_length].rstrip("-")
    if candidate not in used_slugs:
        return candidate
    suffix_num = 2
    while True:
        suffix = f"-{suffix_num}"
        prefix = candidate[: max_length - len(suffix)].rstrip("-")
        numbered = f"{prefix}{suffix}"
        if numbered not in used_slugs:
            return numbered
        suffix_num += 1


def _ko_cat_name(category: str) -> str:
    return category.removeprefix("분류:").strip()


def _is_award_category_ko(category: str) -> bool:
    name = _ko_cat_name(category)
    return name.endswith("상") and not name.endswith(_AWARD_SAFE_SUFFIXES_KO) and len(name) >= 2


def _is_narrow_excluded_category_ko(category: str) -> bool:
    """Check narrowed Korean category rules (M1'): award, suffix-only license, non-library book."""
    name = _ko_cat_name(category)
    if _is_award_category_ko(category):
        return True
    if name.endswith("라이선스"):
        return True
    if "도서" in name and "도서관" not in name:
        return True
    return False


def _is_comparison_category_ko(category: str) -> bool:
    """Match comparison categories only when ending with `비교` (excludes `비교 정렬`)."""
    return _ko_cat_name(category).endswith("비교")


def _is_service_title_ko(title: str) -> bool:
    return "(서비스)" in title or "(웹사이트)" in title or "(기업)" in title


def classify_exclusion(
    page: WikiPage,
    *,
    base_slug: str,
    overrides: ConceptOverrides,
    min_summary_chars: int = DEFAULT_MIN_SUMMARY_CHARS,
    is_explicit_seed: bool = False,
) -> str | None:
    """Return an exclusion reason key if the page should be skipped, else None.

    When `is_explicit_seed` is True (titles explicitly listed in `concept_seeds.yaml`),
    category/title keyword filters are skipped; only `overrides.exclude`, disambiguation,
    and minimum summary length apply (M1').
    """
    if page.title in overrides.exclude_titles or base_slug in overrides.exclude_slugs:
        return "override_exclude"

    lower_title = page.title.lower()
    lower_cats = [cat.lower() for cat in page.categories]

    if (
        page.is_disambiguation
        or "(동음이의)" in page.title
        or "(disambiguation)" in lower_title
        or any("동음이의" in c or "disambiguation" in c for c in lower_cats)
    ):
        return "disambiguation"

    if not is_explicit_seed:
        if (
            page.title.endswith(_LIST_SUFFIXES_KO)
            or "시장 점유율" in page.title
            or lower_title.startswith(_LIST_PREFIXES_EN)
            or any(
                "목록" in c or "lists of" in c or _is_comparison_category_ko(cat)
                for cat, c in zip(page.categories, lower_cats, strict=True)
            )
        ):
            return "list_page"

        keywords = _PERSON_COMPANY_PRODUCT_KO if page.lang == "ko" else _PERSON_COMPANY_PRODUCT_EN
        if any(kw in cat for cat in lower_cats for kw in keywords):
            return "person_company_product"
        if page.lang == "ko" and (
            _is_service_title_ko(page.title)
            or any(_is_narrow_excluded_category_ko(cat) for cat in page.categories)
        ):
            return "person_company_product"

    summary = clean_summary(page.extract)
    if len(summary) < min_summary_chars:
        return "short_summary"

    return None


def _interleave_by_group(
    group_queues: list[tuple[str | None, list[str]]],
    chunk_size: int = 25,
) -> list[tuple[str | None, str]]:
    """Round-robin interleave candidate titles across seed groups in deterministic chunks."""
    indices = [0] * len(group_queues)
    interleaved: list[tuple[str | None, str]] = []
    remaining = True
    while remaining:
        remaining = False
        for i, (building_slug, titles) in enumerate(group_queues):
            start = indices[i]
            if start >= len(titles):
                continue
            end = min(start + chunk_size, len(titles))
            for title in titles[start:end]:
                interleaved.append((building_slug, title))
            indices[i] = end
            if end < len(titles):
                remaining = True
    return interleaved


def _gather_candidates_for_lang(
    mw: MediaWikiClient,
    seeds: ConceptSeeds,
    lang: str,
) -> list[tuple[str | None, str]]:
    """Collect deduplicated candidate (building_slug, title) pairs for a language."""
    seen_titles: set[str] = set()
    group_queues: list[tuple[str | None, list[str]]] = []

    for group in seeds.groups:
        explicit_titles = group.titles_ko if lang == "ko" else group.titles_en
        categories = group.ko_categories if lang == "ko" else group.en_categories
        titles: list[str] = []

        for title in explicit_titles:
            if title not in seen_titles:
                seen_titles.add(title)
                titles.append(title)

        for cat in categories:
            members = mw.fetch_category_members(lang, cat, depth=seeds.depth)
            for title in members:
                if title not in seen_titles:
                    seen_titles.add(title)
                    titles.append(title)

        group_queues.append((group.building_slug, titles))

    return _interleave_by_group(group_queues)


def collect_concepts(
    mw: MediaWikiClient,
    *,
    seeds: ConceptSeeds,
    overrides: ConceptOverrides,
    content_concepts: list[ContentConcept],
    target: int = DEFAULT_TARGET_CONCEPTS,
    min_concepts: int = DEFAULT_MIN_CONCEPTS,
    fetched_at: str | None = None,
    min_summary_chars: int = DEFAULT_MIN_SUMMARY_CHARS,
    max_summary_chars: int = DEFAULT_MAX_SUMMARY_CHARS,
    max_prereqs: int = DEFAULT_MAX_PREREQS,
) -> CollectionResult:
    """Collect CS concepts from Wikipedia (ko first, en fallback) and build DAG fixtures."""
    timestamp = fetched_at or default_fetched_at()

    content_slugs = {c.slug for c in content_concepts}
    content_name_to_slug = {normalize_title(c.name): c.slug for c in content_concepts}
    alias_title_to_slug = {
        title: target_slug
        for title, target_slug in overrides.content_alias.items()
        if target_slug in content_slugs
    }
    alias_norm_to_slug = {
        normalize_title(title): target_slug for title, target_slug in alias_title_to_slug.items()
    }

    used_slugs: set[str] = set(content_slugs)
    seen_page_ids: set[tuple[str, int]] = set()
    seen_en_titles_from_ko: dict[str, str] = {}
    seen_base_slugs_from_ko: dict[str, str] = {}

    # Mapping tables for prerequisite link resolution.
    title_to_slug: dict[tuple[str, str], str] = {
        ("ko", title): slug for title, slug in alias_title_to_slug.items()
    }
    norm_title_to_slug: dict[tuple[str, str], str] = {
        ("ko", norm): slug for norm, slug in alias_norm_to_slug.items()
    }
    redirects_by_lang: dict[str, dict[str, str]] = {"ko": {}, "en": {}}

    collected_meta: list[tuple[ConceptRecord, ConceptSourceRecord, str, str]] = []
    excluded_counter: Counter[str] = Counter()
    skipped_content = 0

    def _match_content_slug(page: WikiPage, base_slug: str) -> str | None:
        if page.title in alias_title_to_slug:
            return alias_title_to_slug[page.title]
        if base_slug in content_slugs:
            return base_slug
        norm = normalize_title(page.title)
        if norm in content_name_to_slug:
            return content_name_to_slug[norm]
        if norm in alias_norm_to_slug:
            return alias_norm_to_slug[norm]
        return None

    explicit_seed_titles: dict[str, set[str]] = {"ko": set(), "en": set()}
    for group in seeds.groups:
        explicit_seed_titles["ko"].update(group.titles_ko)
        explicit_seed_titles["en"].update(group.titles_en)

    def _process_language(lang: str) -> None:
        nonlocal skipped_content
        if len(collected_meta) >= target:
            return

        candidates = _gather_candidates_for_lang(mw, seeds, lang)
        if not candidates:
            return

        lang_explicit = explicit_seed_titles[lang]

        # Fetch in batches of PAGE_BATCH_SIZE (50) and stop once target is reached.
        for start in range(0, len(candidates), PAGE_BATCH_SIZE):
            if len(collected_meta) >= target:
                break
            batch_pairs = candidates[start : start + PAGE_BATCH_SIZE]
            batch_titles = [title for _, title in batch_pairs]
            building_by_requested = {title: bslug for bslug, title in batch_pairs}

            batch_res = mw.fetch_pages_batch(lang, batch_titles, batch_size=PAGE_BATCH_SIZE)
            if batch_res.missing_count:
                excluded_counter["missing_or_invalid"] += batch_res.missing_count

            redirects_by_lang[lang].update(batch_res.redirects)
            # Propagate building assignment and explicit-seed status across redirects.
            for src, dst in batch_res.redirects.items():
                if src in building_by_requested and dst not in building_by_requested:
                    building_by_requested[dst] = building_by_requested[src]
                if src in lang_explicit:
                    lang_explicit.add(dst)

            for page in batch_res.pages:
                if len(collected_meta) >= target:
                    break
                page_key = (lang, page.pageid)
                if page_key in seen_page_ids:
                    continue
                seen_page_ids.add(page_key)

                base_slug = make_base_slug(lang, page.pageid, page.en_title)

                # Always map content concepts for prerequisite resolution, without emitting them.
                matched_content = _match_content_slug(page, base_slug)
                if matched_content is not None:
                    title_to_slug[(lang, page.title)] = matched_content
                    norm_title_to_slug[(lang, normalize_title(page.title))] = matched_content
                    if page.en_title:
                        seen_en_titles_from_ko.setdefault(page.en_title.lower(), matched_content)
                    skipped_content += 1
                    continue

                # Avoid duplicating concepts already collected in Korean when filling from English.
                if lang == "en":
                    existing_slug = seen_en_titles_from_ko.get(
                        page.title.lower()
                    ) or seen_base_slugs_from_ko.get(base_slug)
                    if existing_slug is not None:
                        title_to_slug[("en", page.title)] = existing_slug
                        norm_title_to_slug[("en", normalize_title(page.title))] = existing_slug
                        excluded_counter["duplicate_of_ko"] += 1
                        continue

                reason = classify_exclusion(
                    page,
                    base_slug=base_slug,
                    overrides=overrides,
                    min_summary_chars=min_summary_chars,
                    is_explicit_seed=page.title in lang_explicit,
                )
                if reason is not None:
                    excluded_counter[reason] += 1
                    continue

                slug = allocate_unique_slug(base_slug, used_slugs)
                used_slugs.add(slug)

                building_slug = building_by_requested.get(page.title)
                if slug in overrides.building:
                    building_slug = overrides.building[slug]

                summary = truncate_summary(page.extract, max_chars=max_summary_chars)
                concept_rec = ConceptRecord(
                    slug=slug,
                    name=page.title[:200],
                    summary=summary,
                    building_slug=building_slug,
                    origin="collected",
                )
                source_rec = ConceptSourceRecord(
                    concept_slug=slug,
                    source_url=page.source_url,
                    license=CC_BY_SA_4,
                    language=lang,
                    fetched_at=timestamp,
                )
                collected_meta.append((concept_rec, source_rec, lang, page.title))

                title_to_slug[(lang, page.title)] = slug
                norm_title_to_slug[(lang, normalize_title(page.title))] = slug
                if lang == "ko":
                    seen_base_slugs_from_ko.setdefault(base_slug, slug)
                    if page.en_title:
                        seen_en_titles_from_ko.setdefault(page.en_title.lower(), slug)

    # Korean first, then English fallback if below target.
    _process_language("ko")
    if len(collected_meta) < target:
        _process_language("en")

    if len(collected_meta) < min_concepts:
        raise InsufficientConceptsError(
            f"Collected only {len(collected_meta)} concepts, below required minimum {min_concepts}."
        )

    # Fetch intro links for every collected concept and resolve to known slugs.
    raw_links: dict[str, set[str]] = {}
    for concept_rec, _, lang, wiki_title in collected_meta:
        linked_titles = mw.fetch_intro_links(lang, wiki_title)
        resolved_targets: set[str] = set()
        lang_redirects = redirects_by_lang[lang]

        for target_title in linked_titles:
            canonical = lang_redirects.get(target_title, target_title)
            target_slug = (
                title_to_slug.get((lang, target_title))
                or title_to_slug.get((lang, canonical))
                or norm_title_to_slug.get((lang, normalize_title(target_title)))
                or norm_title_to_slug.get((lang, normalize_title(canonical)))
            )
            if target_slug is None and lang == "ko":
                target_slug = content_name_to_slug.get(normalize_title(target_title))
            if target_slug is None and lang == "en":
                target_slug = seen_en_titles_from_ko.get(canonical.lower())
            if target_slug and target_slug != concept_rec.slug:
                resolved_targets.add(target_slug)

        raw_links[concept_rec.slug] = resolved_targets

    collected_slugs = {c.slug for c, _, _, _ in collected_meta}
    graph = build_prerequisite_graph(
        raw_links,
        collected_slugs=collected_slugs,
        content_slugs=content_slugs,
        max_prereqs=max_prereqs,
        overrides_add=overrides.prereqs_add,
        overrides_remove=overrides.prereqs_remove,
    )

    concepts = [c for c, _, _, _ in collected_meta]
    sources = [s for _, s, _, _ in collected_meta]

    concepts_fixture = serialize_concepts_fixture(concepts, sources)
    concept_timestamps = earliest_source_timestamps(sources)
    links_fixture = serialize_links_fixture(
        graph.edges,
        concept_timestamps,
        fallback_timestamp=timestamp,
    )

    building_counts: Counter[str] = Counter()
    ko_count = 0
    en_count = 0
    for c, s, _, _ in collected_meta:
        building_counts[c.building_slug or "general"] += 1
        if s.language == "ko":
            ko_count += 1
        else:
            en_count += 1

    content_adjacent = sorted(
        {concept_slug for concept_slug, prereq_slug in graph.edges if prereq_slug in content_slugs}
    )

    stats = CollectionStats(
        total_collected=len(concepts),
        ko_count=ko_count,
        en_count=en_count,
        by_building=dict(sorted(building_counts.items())),
        excluded_by_reason=dict(sorted(excluded_counter.items())),
        skipped_content_concepts=skipped_content,
        prerequisite_edges=len(graph.edges),
        removed_mutual_edges=graph.removed_mutual_edges,
        removed_cycle_edges=graph.removed_cycle_edges,
        api_requests=mw.request_count,
    )

    return CollectionResult(
        concepts=concepts,
        sources=sources,
        graph=graph,
        stats=stats,
        fetched_at=timestamp,
        content_adjacent_slugs=content_adjacent,
        concepts_fixture=concepts_fixture,
        links_fixture=links_fixture,
    )
