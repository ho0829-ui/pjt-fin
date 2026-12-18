from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_PAREN_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class ContentConcept:
    """A concept defined under content/<building>/_concepts.yaml (origin=content)."""

    slug: str
    name: str
    building_slug: str
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class SeedGroup:
    building_slug: str | None  # None for `general`
    ko_categories: tuple[str, ...] = ()
    en_categories: tuple[str, ...] = ()
    titles_ko: tuple[str, ...] = ()
    titles_en: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConceptSeeds:
    groups: tuple[SeedGroup, ...]
    depth: int = 1


@dataclass(frozen=True)
class ConceptOverrides:
    exclude_titles: frozenset[str] = field(default_factory=frozenset)
    exclude_slugs: frozenset[str] = field(default_factory=frozenset)
    content_alias: dict[str, str] = field(default_factory=dict)
    building: dict[str, str | None] = field(default_factory=dict)
    prereqs_add: tuple[tuple[str, str], ...] = ()
    prereqs_remove: tuple[tuple[str, str], ...] = ()


def normalize_title(title: str) -> str:
    """Normalize a wiki or content title for matching (strip parenthetical suffix, spaces, case)."""
    stripped = _PAREN_SUFFIX_RE.sub("", title.strip())
    return _WHITESPACE_RE.sub("", stripped).lower()


def load_content_concepts(content_dir: Path) -> list[ContentConcept]:
    """Load all content/*/_concepts.yaml entries sorted by slug."""
    concepts: list[ContentConcept] = []
    if not content_dir.exists():
        return concepts
    for yaml_path in sorted(content_dir.glob("*/_concepts.yaml")):
        building_slug = yaml_path.parent.name
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        if not raw:
            continue
        if not isinstance(raw, list):
            raise ValueError(f"Expected list in {yaml_path}")
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            slug = str(entry.get("slug", "")).strip()
            name = str(entry.get("name", "")).strip()
            if not slug or not name:
                continue
            raw_prereqs = entry.get("prerequisites") or []
            prereqs = tuple(str(p).strip() for p in raw_prereqs if str(p).strip())
            concepts.append(
                ContentConcept(
                    slug=slug,
                    name=name,
                    building_slug=building_slug,
                    prerequisites=prereqs,
                )
            )
    concepts.sort(key=lambda item: item.slug)
    return concepts


def _as_str_tuple(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if not isinstance(raw, list):
        raise ValueError(f"Expected list of strings, got {type(raw).__name__}")
    return tuple(str(x).strip() for x in raw if str(x).strip())


def load_seeds(path: Path) -> ConceptSeeds:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid seeds YAML in {path}")
    depth = int(raw.get("depth", 1))
    if not (0 <= depth <= 2):
        raise ValueError(f"Seed depth must be between 0 and 2, got {depth}")

    groups: list[SeedGroup] = []
    buildings = raw.get("buildings") or {}
    if not isinstance(buildings, dict):
        raise ValueError(f"`buildings` must be a mapping in {path}")
    for building_slug, cfg in buildings.items():
        if not isinstance(cfg, dict):
            continue
        groups.append(
            SeedGroup(
                building_slug=str(building_slug).strip(),
                ko_categories=_as_str_tuple(cfg.get("ko_categories")),
                en_categories=_as_str_tuple(cfg.get("en_categories")),
                titles_ko=_as_str_tuple(cfg.get("titles_ko")),
                titles_en=_as_str_tuple(cfg.get("titles_en")),
            )
        )

    general = raw.get("general")
    if isinstance(general, dict):
        groups.append(
            SeedGroup(
                building_slug=None,
                ko_categories=_as_str_tuple(general.get("ko_categories")),
                en_categories=_as_str_tuple(general.get("en_categories")),
                titles_ko=_as_str_tuple(general.get("titles_ko")),
                titles_en=_as_str_tuple(general.get("titles_en")),
            )
        )

    return ConceptSeeds(groups=tuple(groups), depth=depth)


def load_overrides(path: Path | None) -> ConceptOverrides:
    if path is None or not path.exists():
        return ConceptOverrides()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not raw:
        return ConceptOverrides()
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid overrides YAML in {path}")

    exclude_raw = raw.get("exclude") or {}
    if isinstance(exclude_raw, list):
        exclude_titles = frozenset(str(x).strip() for x in exclude_raw if str(x).strip())
        exclude_slugs: frozenset[str] = frozenset()
    elif isinstance(exclude_raw, dict):
        exclude_titles = frozenset(_as_str_tuple(exclude_raw.get("titles")))
        exclude_slugs = frozenset(_as_str_tuple(exclude_raw.get("slugs")))
    else:
        raise ValueError(f"Invalid `exclude` in {path}")

    alias_raw = raw.get("content_alias") or {}
    if not isinstance(alias_raw, dict):
        raise ValueError(f"Invalid `content_alias` in {path}")
    content_alias: dict[str, str] = {}
    for wiki_title, target_slug in alias_raw.items():
        title_str = str(wiki_title).strip()
        slug_str = str(target_slug).strip()
        if title_str and slug_str:
            content_alias[title_str] = slug_str

    building_raw = raw.get("building") or {}
    if not isinstance(building_raw, dict):
        raise ValueError(f"Invalid `building` in {path}")
    building_map: dict[str, str | None] = {}
    for slug, bslug in building_raw.items():
        building_map[str(slug).strip()] = None if bslug is None else str(bslug).strip()

    prereqs_raw = raw.get("prerequisites") or {}
    if not isinstance(prereqs_raw, dict):
        raise ValueError(f"Invalid `prerequisites` in {path}")

    def _parse_edges(items: Any) -> tuple[tuple[str, str], ...]:
        if not items:
            return ()
        edges: list[tuple[str, str]] = []
        for item in items:
            if isinstance(item, dict) and item.get("concept") and item.get("prerequisite"):
                edges.append((str(item["concept"]).strip(), str(item["prerequisite"]).strip()))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                edges.append((str(item[0]).strip(), str(item[1]).strip()))
        return tuple(edges)

    return ConceptOverrides(
        exclude_titles=exclude_titles,
        exclude_slugs=exclude_slugs,
        content_alias=content_alias,
        building=building_map,
        prereqs_add=_parse_edges(prereqs_raw.get("add")),
        prereqs_remove=_parse_edges(prereqs_raw.get("remove")),
    )
