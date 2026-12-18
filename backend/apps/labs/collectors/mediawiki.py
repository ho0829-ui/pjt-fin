from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

WIKI_USER_AGENT = "pjt-fin-cs-campus/0.1 (https://github.com/ho0829-ui/pjt-fin)"
WIKI_API_URLS: dict[str, str] = {
    "ko": "https://ko.wikipedia.org/w/api.php",
    "en": "https://en.wikipedia.org/w/api.php",
}
WIKI_PAGE_PREFIX: dict[str, str] = {
    "ko": "https://ko.wikipedia.org/wiki/",
    "en": "https://en.wikipedia.org/wiki/",
}
CATEGORY_PREFIX: dict[str, str] = {
    "ko": "분류:",
    "en": "Category:",
}
HTTP_TIMEOUT_SEC = 10.0
MAX_LAG_SEC = 5
MAX_RETRIES = 3
PAGE_BATCH_SIZE = 50
RETRYABLE_STATUS_CODES = frozenset({429, 503})

_SKIP_SUBCAT_KEYWORDS_KO = (
    "인물",
    "기업",
    "회사",
    "협회",
    "연구소",
    "학회",
    "대회",
    "올림피아드",
    "인터넷 서비스",
    "온라인 서비스",
    "소셜 네트워크 서비스",
    "배포판",
    "법률",
    "점유율",
    "목록",
    "역사",
    "단체",
    "기관",
    "대학교",
    "제품",
    "게임",
    "웹사이트",
    "토막글",
    "위키프로젝트",
    "사용자",
    "동음이의",
    "연도",
    "잡지",
    "저널",
    "서적",
    "영화",
    "만화",
)
_SKIP_SUBCAT_KEYWORDS_EN = (
    "people",
    "scientists",
    "programmers",
    "companies",
    "corporations",
    "lists",
    "history",
    "organizations",
    "universities",
    "products",
    "games",
    "websites",
    "stubs",
    "wikiproject",
    "disambiguation",
    "journals",
    "books",
    "magazines",
)


class MediaWikiError(RuntimeError):
    """Raised when MediaWiki API requests fail after retries."""


@dataclass(frozen=True)
class WikiPage:
    pageid: int
    title: str
    lang: str
    extract: str
    categories: tuple[str, ...] = ()
    en_title: str | None = None
    source_url: str = ""
    is_disambiguation: bool = False


@dataclass
class BatchFetchResult:
    pages: list[WikiPage] = field(default_factory=list)
    redirects: dict[str, str] = field(default_factory=dict)
    missing_count: int = 0


def make_http_client() -> httpx.Client:
    """Create the httpx client for MediaWiki API calls (monkeypatched in tests)."""
    return httpx.Client(
        headers={"User-Agent": WIKI_USER_AGENT},
        timeout=HTTP_TIMEOUT_SEC,
        follow_redirects=True,
    )


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    if seconds < 0:
        return 0.0
    return min(seconds, 60.0)


def _should_skip_subcategory(lang: str, category_title: str) -> bool:
    lowered = category_title.lower()
    keywords = _SKIP_SUBCAT_KEYWORDS_KO if lang == "ko" else _SKIP_SUBCAT_KEYWORDS_EN
    if any(kw in lowered for kw in keywords):
        return True
    if lang == "ko":
        stripped = category_title.removeprefix("분류:").strip()
        if stripped.endswith("비교"):
            return True
    return False


def build_wiki_url(lang: str, title: str) -> str:
    encoded = quote(title.replace(" ", "_"), safe="/:(),-._~")
    return f"{WIKI_PAGE_PREFIX[lang]}{encoded}"


class MediaWikiClient:
    """Serial MediaWiki Action API client honoring Wikimedia HTTP etiquette (§5-4)."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        request_delay: float = 0.0,
        max_retries: int = MAX_RETRIES,
        backoff_base: float = 1.0,
    ) -> None:
        self._external_client = client
        self._owned_client: httpx.Client | None = None
        self._sleep = sleep
        self._request_delay = request_delay
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self.request_count = 0

    def __enter__(self) -> MediaWikiClient:
        if self._external_client is None:
            self._owned_client = make_http_client()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._owned_client is not None:
            self._owned_client.close()
            self._owned_client = None

    @property
    def _client(self) -> httpx.Client:
        if self._external_client is not None:
            return self._external_client
        if self._owned_client is None:
            self._owned_client = make_http_client()
        return self._owned_client

    def _get_json(self, lang: str, params: dict[str, Any]) -> dict[str, Any]:
        if lang not in WIKI_API_URLS:
            raise ValueError(f"Unsupported MediaWiki language: {lang}")

        url = WIKI_API_URLS[lang]
        query = {
            "format": "json",
            "formatversion": "2",
            "maxlag": str(MAX_LAG_SEC),
            **params,
        }

        last_error = "unknown error"
        for attempt in range(self._max_retries + 1):
            if self.request_count > 0 and self._request_delay > 0:
                self._sleep(self._request_delay)
            self.request_count += 1

            try:
                resp = self._client.get(url, params=query)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = type(exc).__name__
                if attempt >= self._max_retries:
                    raise MediaWikiError(
                        f"MediaWiki request failed after {self._max_retries} retries ({last_error})"
                    ) from exc
                self._sleep(self._backoff_base * (2**attempt))
                continue

            if resp.status_code in RETRYABLE_STATUS_CODES:
                last_error = f"HTTP {resp.status_code}"
                if attempt >= self._max_retries:
                    raise MediaWikiError(
                        f"MediaWiki returned {last_error} after {self._max_retries} retries"
                    )
                delay = _parse_retry_after(resp.headers.get("Retry-After"))
                if delay is None:
                    delay = self._backoff_base * (2**attempt)
                self._sleep(delay)
                continue

            if resp.status_code >= 400:
                raise MediaWikiError(f"MediaWiki returned HTTP {resp.status_code}")

            try:
                data = resp.json()
            except ValueError as exc:
                raise MediaWikiError("MediaWiki returned invalid JSON") from exc

            if not isinstance(data, dict):
                raise MediaWikiError("MediaWiki returned unexpected payload shape")

            error_obj = data.get("error")
            if isinstance(error_obj, dict):
                code = str(error_obj.get("code", ""))
                if code == "maxlag":
                    last_error = "maxlag"
                    if attempt >= self._max_retries:
                        raise MediaWikiError(
                            f"MediaWiki maxlag persisted after {self._max_retries} retries"
                        )
                    delay = _parse_retry_after(resp.headers.get("Retry-After"))
                    if delay is None:
                        delay = self._backoff_base * (2**attempt)
                    self._sleep(delay)
                    continue
                raise MediaWikiError(f"MediaWiki API error: {code}")

            return data

        raise MediaWikiError(f"MediaWiki request failed ({last_error})")

    def fetch_category_members(
        self,
        lang: str,
        category: str,
        *,
        depth: int = 1,
        max_subcats_per_category: int = 25,
    ) -> list[str]:
        """Collect namespace-0 article titles from a category up to `depth` (<= 2)."""
        max_depth = max(0, min(depth, 2))
        prefix = CATEGORY_PREFIX[lang]
        root_title = category if category.startswith(prefix) else f"{prefix}{category}"

        visited_cats: set[str] = {root_title}
        queue: deque[tuple[str, int]] = deque([(root_title, 0)])
        seen_articles: set[str] = set()
        articles: list[str] = []

        while queue:
            cat_title, current_depth = queue.popleft()
            cmnamespace = "0|14" if current_depth < max_depth else "0"
            subcats_added = 0
            cont: dict[str, Any] = {}

            while True:
                params: dict[str, Any] = {
                    "action": "query",
                    "list": "categorymembers",
                    "cmtitle": cat_title,
                    "cmnamespace": cmnamespace,
                    "cmlimit": "500",
                    **cont,
                }
                data = self._get_json(lang, params)
                members = data.get("query", {}).get("categorymembers", [])
                for member in members:
                    ns = member.get("ns")
                    title = str(member.get("title", "")).strip()
                    if not title:
                        continue
                    if ns == 0:
                        if title not in seen_articles:
                            seen_articles.add(title)
                            articles.append(title)
                    elif ns == 14 and current_depth < max_depth:
                        if (
                            title not in visited_cats
                            and subcats_added < max_subcats_per_category
                            and not _should_skip_subcategory(lang, title)
                        ):
                            visited_cats.add(title)
                            queue.append((title, current_depth + 1))
                            subcats_added += 1

                next_cont = data.get("continue")
                if isinstance(next_cont, dict) and next_cont:
                    cont = {k: str(v) for k, v in next_cont.items()}
                else:
                    break

        return articles

    def fetch_pages_batch(
        self,
        lang: str,
        titles: list[str],
        *,
        batch_size: int = PAGE_BATCH_SIZE,
    ) -> BatchFetchResult:
        """Fetch intro extract, categories, langlinks, canonical URL, and disambiguation flags."""
        result = BatchFetchResult()
        if not titles:
            return result

        for start in range(0, len(titles), batch_size):
            chunk = titles[start : start + batch_size]
            merged_pages: dict[int, dict[str, Any]] = {}
            missing_in_chunk: set[str] = set()
            normalized_map: dict[str, str] = {}
            redirect_map: dict[str, str] = {}
            cont: dict[str, Any] = {}

            props = "extracts|categories|info|pageprops"
            if lang == "ko":
                props = "extracts|categories|langlinks|info|pageprops"

            while True:
                params: dict[str, Any] = {
                    "action": "query",
                    "titles": "|".join(chunk),
                    "redirects": "1",
                    "prop": props,
                    "exintro": "1",
                    "explaintext": "1",
                    "exlimit": "max",
                    "cllimit": "max",
                    "clshow": "!hidden",
                    "inprop": "url",
                    "ppprop": "disambiguation",
                    **cont,
                }
                if lang == "ko":
                    params["lllang"] = "en"
                    params["lllimit"] = "max"

                data = self._get_json(lang, params)
                query = data.get("query", {})

                for item in query.get("normalized", []):
                    src = str(item.get("from", "")).strip()
                    dst = str(item.get("to", "")).strip()
                    if src and dst:
                        normalized_map[src] = dst

                for item in query.get("redirects", []):
                    src = str(item.get("from", "")).strip()
                    dst = str(item.get("to", "")).strip()
                    if src and dst:
                        redirect_map[src] = dst
                        result.redirects[src] = dst

                for page in query.get("pages", []):
                    if page.get("missing") or page.get("invalid"):
                        missing_in_chunk.add(str(page.get("title", "")))
                        continue
                    if page.get("ns", 0) != 0:
                        continue
                    pageid = page.get("pageid")
                    if not isinstance(pageid, int) or pageid <= 0:
                        continue

                    slot = merged_pages.setdefault(
                        pageid,
                        {
                            "pageid": pageid,
                            "title": str(page.get("title", "")).strip(),
                            "extract": "",
                            "categories": [],
                            "category_set": set(),
                            "en_title": None,
                            "fullurl": "",
                            "is_disambiguation": False,
                        },
                    )
                    if page.get("title"):
                        slot["title"] = str(page["title"]).strip()
                    if page.get("extract") and not slot["extract"]:
                        slot["extract"] = str(page["extract"])
                    if page.get("fullurl") and not slot["fullurl"]:
                        slot["fullurl"] = str(page["fullurl"])
                    pageprops = page.get("pageprops")
                    if isinstance(pageprops, dict) and "disambiguation" in pageprops:
                        slot["is_disambiguation"] = True
                    for cat in page.get("categories", []):
                        cat_title = str(cat.get("title", "")).strip()
                        if cat_title and cat_title not in slot["category_set"]:
                            slot["category_set"].add(cat_title)
                            slot["categories"].append(cat_title)
                    if lang == "ko" and slot["en_title"] is None:
                        for ll in page.get("langlinks", []):
                            if ll.get("lang") == "en" and ll.get("title"):
                                slot["en_title"] = str(ll["title"]).strip()
                                break

                next_cont = data.get("continue")
                if isinstance(next_cont, dict) and next_cont:
                    cont = {k: str(v) for k, v in next_cont.items()}
                else:
                    break

            result.missing_count += len(missing_in_chunk)

            # Preserve requested title order while deduplicating redirected pages.
            by_title = {p["title"]: p for p in merged_pages.values()}
            emitted_ids: set[int] = set()
            ordered_slots: list[dict[str, Any]] = []
            for requested in chunk:
                resolved = normalized_map.get(requested, requested)
                resolved = redirect_map.get(resolved, resolved)
                slot = by_title.get(resolved)
                if slot is not None and slot["pageid"] not in emitted_ids:
                    emitted_ids.add(slot["pageid"])
                    ordered_slots.append(slot)
            # Append any remaining merged pages deterministically by pageid.
            for pageid in sorted(merged_pages):
                if pageid not in emitted_ids:
                    ordered_slots.append(merged_pages[pageid])

            for slot in ordered_slots:
                title = slot["title"]
                fullurl = slot["fullurl"]
                if not fullurl.startswith(WIKI_PAGE_PREFIX[lang]):
                    fullurl = build_wiki_url(lang, title)
                en_title = title if lang == "en" else slot["en_title"]
                result.pages.append(
                    WikiPage(
                        pageid=slot["pageid"],
                        title=title,
                        lang=lang,
                        extract=slot["extract"],
                        categories=tuple(slot["categories"]),
                        en_title=en_title,
                        source_url=fullurl,
                        is_disambiguation=slot["is_disambiguation"],
                    )
                )

        return result

    def fetch_intro_links(self, lang: str, title: str) -> list[str]:
        """Return namespace-0 existing internal link titles from the lead section (section=0)."""
        try:
            data = self._get_json(
                lang,
                {
                    "action": "parse",
                    "page": title,
                    "section": "0",
                    "prop": "links",
                    "redirects": "1",
                },
            )
        except MediaWikiError as exc:
            # Some pages fail parse with missingtitle/nosuchsection; treat as no links.
            if "nosuchsection" in str(exc) or "missingtitle" in str(exc):
                return []
            raise

        parse_obj = data.get("parse", {})
        links = parse_obj.get("links", [])
        seen: set[str] = set()
        targets: list[str] = []
        for link in links:
            if link.get("ns") != 0:
                continue
            if not link.get("exists", True):
                continue
            target = str(link.get("title") or link.get("*") or "").strip()
            if target and target not in seen:
                seen.add(target)
                targets.append(target)
        return targets
