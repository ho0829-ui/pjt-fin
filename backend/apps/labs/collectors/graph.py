from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GraphResult:
    """Result of building a DAG of concept prerequisites."""

    edges: tuple[tuple[str, str], ...] = ()  # (concept_slug, prerequisite_slug)
    removed_mutual_edges: int = 0
    removed_cycle_edges: int = 0
    in_degree: dict[str, int] = field(default_factory=dict)


def has_cycle(adj: Mapping[str, Iterable[str]]) -> bool:
    """Return True if the directed graph `adj` (node -> prerequisites) contains any cycle."""
    # 0 = unvisited, 1 = visiting (in stack), 2 = visited
    state: dict[str, int] = {}
    nodes = sorted(set(adj.keys()) | {v for vs in adj.values() for v in vs})

    def _dfs(u: str) -> bool:
        state[u] = 1
        for v in sorted(adj.get(u, ())):
            v_state = state.get(v, 0)
            if v_state == 1:
                return True
            if v_state == 0 and _dfs(v):
                return True
        state[u] = 2
        return False

    return any(state.get(node, 0) == 0 and _dfs(node) for node in nodes)


def _can_reach(adj: Mapping[str, list[str]], start: str, target: str) -> bool:
    """Return True if `target` is reachable from `start` following directed edges in `adj`."""
    visited: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node in visited:
            continue
        visited.add(node)
        stack.extend(adj.get(node, ()))
    return False


def build_prerequisite_graph(
    raw_links: Mapping[str, Iterable[str]],
    *,
    collected_slugs: set[str],
    content_slugs: set[str] | None = None,
    max_prereqs: int = 3,
    overrides_add: Iterable[tuple[str, str]] = (),
    overrides_remove: Iterable[tuple[str, str]] = (),
) -> GraphResult:
    """Construct a deterministic DAG of prerequisite edges (§5-3).

    `raw_links[A]` contains candidate prerequisite slugs `B` linked from `A`'s intro.
    Direction: edge `(A, B)` means "`B` is a prerequisite of `A`".
    """
    content_set = set(content_slugs or ())
    valid_nodes = collected_slugs | content_set

    # 1. Filter candidates to valid targets and exclude self-loops.
    #    Also compute in-degree across all raw intro links (including content nodes if supplied)
    #    so foundationality reflects how often each concept is referenced.
    candidates: dict[str, set[str]] = {}
    in_degree_counter: Counter[str] = Counter()
    for concept_slug in sorted(raw_links.keys()):
        if concept_slug not in valid_nodes:
            continue
        targets = {
            target
            for target in raw_links[concept_slug]
            if target in valid_nodes and target != concept_slug
        }
        for target in targets:
            in_degree_counter[target] += 1
        if concept_slug in collected_slugs:
            candidates[concept_slug] = targets

    in_degree = {slug: in_degree_counter.get(slug, 0) for slug in valid_nodes}

    # 2. Resolve mutual links (A -> B and B -> A): keep only the direction whose prerequisite
    #    has higher in-degree (tie-break: content concept preferred, then smaller slug).
    removed_mutual = 0
    for a in sorted(candidates.keys()):
        for b in sorted(list(candidates[a])):
            if b in candidates and a in candidates[b] and a < b:
                deg_a = in_degree[a]
                deg_b = in_degree[b]
                if deg_b > deg_a:
                    # B is more foundational -> keep (A, B), drop (B, A)
                    candidates[b].discard(a)
                elif deg_a > deg_b:
                    # A is more foundational -> keep (B, A), drop (A, B)
                    candidates[a].discard(b)
                else:
                    # Tie-breaker: prefer content concept, else smaller slug (a < b).
                    a_is_content = a in content_set
                    b_is_content = b in content_set
                    if b_is_content and not a_is_content:
                        candidates[b].discard(a)
                    else:
                        candidates[a].discard(b)
                removed_mutual += 1

    # 3. Cap prerequisites per concept at `max_prereqs` (most referenced first, slug tie-break).
    adj: dict[str, list[str]] = {}
    for concept_slug in sorted(collected_slugs):
        cands = candidates.get(concept_slug, set())
        ranked = sorted(cands, key=lambda b: (-in_degree.get(b, 0), b))
        adj[concept_slug] = ranked[:max_prereqs]

    # 4. Remove cycles via deterministic 3-color DFS (removing back-edges).
    state: dict[str, int] = {}
    removed_cycle = 0

    def _dfs_prune(u: str) -> None:
        nonlocal removed_cycle
        state[u] = 1
        kept: list[str] = []
        for v in adj.get(u, []):
            v_state = state.get(v, 0)
            if v_state == 1:
                removed_cycle += 1
                continue
            kept.append(v)
            if v_state == 0:
                _dfs_prune(v)
        adj[u] = kept
        state[u] = 2

    for node in sorted(adj.keys()):
        if state.get(node, 0) == 0:
            _dfs_prune(node)

    # 5. Apply human overrides last: remove first, then add (preserving DAG & max_prereqs).
    remove_set = set(overrides_remove)
    if remove_set:
        for concept_slug, prereqs in adj.items():
            adj[concept_slug] = [p for p in prereqs if (concept_slug, p) not in remove_set]

    for concept_slug, prereq_slug in overrides_add:
        if concept_slug == prereq_slug:
            continue
        if concept_slug not in valid_nodes or prereq_slug not in valid_nodes:
            continue
        prereqs = adj.setdefault(concept_slug, [])
        if prereq_slug in prereqs:
            continue
        # Reject any override edge that would introduce a cycle.
        if _can_reach(adj, prereq_slug, concept_slug):
            continue
        if len(prereqs) >= max_prereqs:
            prereqs.pop()
        prereqs.append(prereq_slug)

    # 6. Collect sorted deterministic edge list.
    edges = tuple(
        sorted(
            (concept_slug, prereq_slug)
            for concept_slug, prereqs in adj.items()
            for prereq_slug in prereqs
        )
    )
    return GraphResult(
        edges=edges,
        removed_mutual_edges=removed_mutual,
        removed_cycle_edges=removed_cycle,
        in_degree=in_degree,
    )
