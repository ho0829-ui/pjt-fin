from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.core.management import call_command
from django.test import override_settings

from apps.campus.models import Building
from apps.labs.collectors.content import load_content_concepts
from apps.labs.collectors.graph import has_cycle
from apps.labs.models import Concept, ConceptOrigin, ConceptPrerequisite, ConceptSource, Video

FIXTURES_DIR = Path(settings.BASE_DIR) / "fixtures"
CONTENT_DIR = Path(settings.REPO_ROOT) / "content"
WIKI_ALLOWED_PREFIXES = ("https://ko.wikipedia.org/", "https://en.wikipedia.org/")


def _seed_buildings_and_content_concepts() -> list[str]:
    """Replicate sync_content's Building + origin=content Concept rows for loaddata tests."""
    buildings_yaml = yaml.safe_load((CONTENT_DIR / "_buildings.yaml").read_text(encoding="utf-8"))
    buildings_by_slug: dict[str, Building] = {}
    for entry in buildings_yaml["buildings"]:
        building, _ = Building.objects.update_or_create(
            slug=entry["slug"],
            defaults={
                "kind": entry["kind"],
                "name": entry["name"],
                "status": entry["status"],
                "map_slot": entry["map_slot"],
                "theme": entry.get("theme"),
                "module_key": entry.get("module_key"),
                "color": entry["color"],
                "sort_order": entry["sort_order"],
            },
        )
        buildings_by_slug[building.slug] = building

    content_concepts = load_content_concepts(CONTENT_DIR)
    content_slugs: list[str] = []
    for item in content_concepts:
        Concept.objects.update_or_create(
            slug=item.slug,
            defaults={
                "name": item.name,
                "building": buildings_by_slug[item.building_slug],
                "origin": ConceptOrigin.CONTENT,
            },
        )
        content_slugs.append(item.slug)

    for item in content_concepts:
        concept = Concept.objects.get_by_natural_key(item.slug)
        for prereq_slug in item.prerequisites:
            prereq = Concept.objects.get_by_natural_key(prereq_slug)
            ConceptPrerequisite.objects.get_or_create(concept=concept, prerequisite=prereq)

    return content_slugs


def test_committed_fixtures_have_timestamps_and_no_content_slug_overlap() -> None:
    content_slugs = {c.slug for c in load_content_concepts(CONTENT_DIR)}
    assert content_slugs, "Expected at least one content concept under content/*/_concepts.yaml"

    fixture_slugs: set[str] = set()
    for name in ("concepts.json", "concept_links.json", "videos.json"):
        path = FIXTURES_DIR / name
        assert path.exists(), f"Missing fixture file: {path}"
        records = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(records, list)
        for record in records:
            assert "pk" not in record
            fields = record["fields"]
            assert fields.get("created_at"), f"Missing created_at in {name}: {record}"
            assert fields.get("updated_at"), f"Missing updated_at in {name}: {record}"
            if record["model"] == "labs.concept":
                fixture_slugs.add(fields["slug"])

    assert len(fixture_slugs) >= 500
    assert fixture_slugs.isdisjoint(content_slugs), (
        f"Fixture slugs overlap with content concepts: {sorted(fixture_slugs & content_slugs)}"
    )
    # L1: aliased duplicates of content concepts must not appear in concepts.json
    assert "scheduling-computing" not in fixture_slugs
    assert "round-robin-scheduling" not in fixture_slugs
    # L2: B+ tree uses semantic `-plus` slug instead of collision suffix `b-tree-2`
    # (defined by the DB lab content, so look in both sets)
    all_slugs = fixture_slugs | content_slugs
    assert "b-plus-tree" in all_slugs
    assert "b-tree-2" not in all_slugs
    # M1' + seed enhancement: restored core concepts and major RDBMS must be present
    expected_core = {
        "quicksort",
        "merge-sort",
        "redblack-tree",
        "trie",
        "transport-layer-security",
        "disjoint-set-data-structure",
        "docker-software",
        "tor-network",
        "i2p",
        "mysql",
        "postgresql",
        "sqlite",
    }
    assert expected_core <= fixture_slugs, f"Missing core slugs: {expected_core - fixture_slugs}"
    # Every slug matches Django `<slug:slug>` regex
    for slug in fixture_slugs:
        assert re.fullmatch(r"[-a-zA-Z0-9_]+", slug), f"Invalid slug format: {slug}"

    # Nit 3: no empty parentheses, `(동음이의)`, or hanja-dash artifacts left in summaries
    concepts_records = json.loads((FIXTURES_DIR / "concepts.json").read_text(encoding="utf-8"))
    for record in concepts_records:
        if record["model"] == "labs.concept":
            summary = record["fields"]["summary"]
            assert "(동음이의)" not in summary, f"Disambig marker in {record['fields']['slug']}"
            assert "( )" not in summary and "()" not in summary, (
                f"Empty parens in {record['fields']['slug']}"
            )
            assert not re.search(
                r"\(\s*-\s*(?=[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])|\(\s+-\s+",
                summary,
            ), f"Hanja-dash paren artifact in {record['fields']['slug']}"


@pytest.mark.django_db
@override_settings(FIXTURE_DIRS=[FIXTURES_DIR])
def test_loaddata_committed_fixtures_end_to_end_and_invariants() -> None:
    content_slugs = set(_seed_buildings_and_content_concepts())

    call_command("loaddata", "concepts", "concept_links", "videos", verbosity=0)

    # Idempotent reload via natural keys
    call_command("loaddata", "concepts", "concept_links", "videos", verbosity=0)

    # Content concepts remain origin=content (never overwritten by collected fixtures)
    for slug in content_slugs:
        assert Concept.objects.get_by_natural_key(slug).origin == ConceptOrigin.CONTENT

    collected_qs = Concept.objects.filter(origin=ConceptOrigin.COLLECTED)
    collected_count = collected_qs.count()
    assert collected_count >= 500

    # Every collected concept has >= 1 CC BY-SA 4.0 Wikipedia ConceptSource
    sources_by_concept: dict[int, list[ConceptSource]] = defaultdict(list)
    for src in ConceptSource.objects.select_related("concept"):
        sources_by_concept[src.concept_id].append(src)

    for concept in collected_qs:
        sources = sources_by_concept.get(concept.id, [])
        assert len(sources) >= 1, f"Concept {concept.slug} has no ConceptSource"
        for src in sources:
            assert src.license == "CC BY-SA 4.0"
            assert src.source_url.startswith(WIKI_ALLOWED_PREFIXES), (
                f"Unexpected source_url for {concept.slug}: {src.source_url}"
            )

    # Prerequisite graph is a DAG and every concept has <= 3 prerequisites
    adj: dict[str, list[str]] = defaultdict(list)
    for edge in ConceptPrerequisite.objects.select_related("concept", "prerequisite"):
        adj[edge.concept.slug].append(edge.prerequisite.slug)

    for concept_slug, prereqs in adj.items():
        assert len(prereqs) <= 3, f"Concept {concept_slug} has {len(prereqs)} prerequisites (> 3)"
    assert not has_cycle(adj), "Prerequisite graph contains a cycle"


@pytest.mark.django_db
@override_settings(FIXTURE_DIRS=[FIXTURES_DIR])
def test_videos_cover_content_concepts_when_collected() -> None:
    videos_data = json.loads((FIXTURES_DIR / "videos.json").read_text(encoding="utf-8"))
    assert isinstance(videos_data, list)
    if not videos_data:
        # When YOUTUBE_API_KEY is unavailable, videos.json is committed as [].
        return

    content_slugs = _seed_buildings_and_content_concepts()
    call_command("loaddata", "concepts", "concept_links", "videos", verbosity=0)

    covered = set(
        Video.objects.filter(concept__slug__in=content_slugs).values_list(
            "concept__slug", flat=True
        )
    )
    missing = sorted(set(content_slugs) - covered)
    assert not missing, f"Content concepts missing videos: {missing}"


@pytest.mark.django_db
def test_loaddata_by_explicit_paths_without_fixture_dirs_override() -> None:
    _seed_buildings_and_content_concepts()
    call_command(
        "loaddata",
        str(FIXTURES_DIR / "concepts.json"),
        str(FIXTURES_DIR / "concept_links.json"),
        str(FIXTURES_DIR / "videos.json"),
        verbosity=0,
    )
    assert Concept.objects.filter(origin=ConceptOrigin.COLLECTED).count() >= 500
