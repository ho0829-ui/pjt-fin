import type { ConceptGraphItem, ConceptRef } from "@/api/concepts";
import type { MyProgressItem } from "@/api/myLab";

/** 연구동 하나가 노선 하나다. 연구동이 없는 개념은 공통 노선에 모은다. */
export const METRO_LINES = [
  { key: "os", label: "운영체제", color: "var(--color-building-os)" },
  { key: "network", label: "네트워크", color: "var(--color-building-network)" },
  { key: "db", label: "DB", color: "var(--color-building-db)" },
  { key: "ds", label: "자료구조", color: "var(--color-building-ds)" },
  { key: "common", label: "공통", color: "var(--ios-gray)" },
] as const;

export type MetroLine = (typeof METRO_LINES)[number];
export type MetroLineKey = MetroLine["key"];
export type StationStatus = "none" | "in_progress" | "completed";

export function lineOf(buildingSlug: string | null): MetroLine {
  return METRO_LINES.find((line) => line.key === buildingSlug) ?? METRO_LINES[4];
}

/** 실험과 이어진 핵심 개념인지. 나머지는 위키백과에서 모은 개념이다. */
export function isCore(concept: ConceptGraphItem): boolean {
  return concept.origin === "content";
}

export interface Station {
  concept: ConceptGraphItem;
  row: number;
  lane: number;
  /** 바로 앞 역. 없으면 출발역 */
  parent: { row: number; lane: number } | null;
  /** 앞 역 말고도 먼저 알아야 하는 개념 이름 */
  transfers: string[];
}

export interface MetroLayout {
  stations: Station[];
  lanes: number;
}

/**
 * 한 줄에 역 하나씩, 선수 개념에서 다음 개념으로 내려가는 노선을 만든다.
 * 선수 개념이 여럿이면 노선 안의 첫 번째를 앞 역으로 삼고 나머지는 환승으로 표시한다.
 * 가장 긴 가지가 줄기를 잇고 나머지는 옆으로 갈라지므로 갈래 수가 적게 유지된다.
 */
export function layoutLine(
  concepts: readonly ConceptGraphItem[],
  nameBySlug: ReadonlyMap<string, string>,
): MetroLayout {
  const inLine = new Map(concepts.map((concept) => [concept.slug, concept]));
  const parentOf = new Map<string, string>();

  /** 수집한 개념은 서로 선수로 물려 있을 수 있다. 돌아오는 연결은 앞 역으로 쓰지 않는다. */
  const leadsBack = (from: string, target: string): boolean => {
    let current: string | undefined = from;
    while (current !== undefined) {
      if (current === target) return true;
      current = parentOf.get(current);
    }
    return false;
  };

  const children = new Map<string, ConceptGraphItem[]>();
  const roots: ConceptGraphItem[] = [];
  for (const concept of concepts) {
    const parent = concept.prerequisite_slugs.find(
      (slug) => inLine.has(slug) && !leadsBack(slug, concept.slug),
    );
    if (parent === undefined) {
      roots.push(concept);
      continue;
    }
    parentOf.set(concept.slug, parent);
    children.set(parent, [...(children.get(parent) ?? []), concept]);
  }

  const sizes = new Map<string, number>();
  const sizeOf = (concept: ConceptGraphItem): number => {
    const known = sizes.get(concept.slug);
    if (known !== undefined) return known;
    const size = (children.get(concept.slug) ?? []).reduce((sum, c) => sum + sizeOf(c), 1);
    sizes.set(concept.slug, size);
    return size;
  };

  const stations: Station[] = [];
  let lanes = 1;
  const place = (concept: ConceptGraphItem, lane: number, parent: Station | null): void => {
    const parentSlug = parentOf.get(concept.slug);
    const station: Station = {
      concept,
      row: stations.length,
      lane,
      parent: parent && { row: parent.row, lane: parent.lane },
      transfers: concept.prerequisite_slugs
        .filter((slug) => slug !== parentSlug && slug !== concept.slug)
        .map((slug) => nameBySlug.get(slug))
        .filter((name) => name !== undefined),
    };
    stations.push(station);
    lanes = Math.max(lanes, lane + 1);
    const next = [...(children.get(concept.slug) ?? [])].sort((a, b) => sizeOf(a) - sizeOf(b));
    next.forEach((child, index) => {
      place(child, index === next.length - 1 ? lane : lane + 1, station);
    });
  };
  [...roots].sort((a, b) => sizeOf(b) - sizeOf(a)).forEach((root) => place(root, 0, null));

  return { stations, lanes };
}

/** 실험 진행 상태를 개념별로 모은다. 하나라도 마쳤으면 지나온 역이다. */
export function statusByConcept(
  progress: readonly MyProgressItem[],
): ReadonlyMap<string, StationStatus> {
  const result = new Map<string, StationStatus>();
  for (const item of progress) {
    if (item.status !== "completed" && item.status !== "in_progress") continue;
    for (const slug of item.concept_slugs) {
      if (result.get(slug) !== "completed") result.set(slug, item.status);
    }
  }
  return result;
}

/** 이름·영문 slug로 찾는다. 앞부분이 맞는 것을 먼저 보인다. */
export function searchConcepts(
  concepts: readonly ConceptGraphItem[],
  query: string,
): ConceptGraphItem[] {
  const normalize = (text: string) => text.toLowerCase().replace(/[\s-]/g, "");
  const needle = normalize(query);
  if (!needle) return [];
  const rank = (concept: ConceptGraphItem): number => {
    const name = normalize(concept.name);
    if (name.startsWith(needle)) return isCore(concept) ? 0 : 1;
    if (name.includes(needle)) return 2;
    return normalize(concept.slug).includes(needle) ? 3 : 4;
  };
  return concepts
    .map((concept) => ({ concept, order: rank(concept) }))
    .filter(({ order }) => order < 4)
    .sort((a, b) => a.order - b.order || a.concept.name.localeCompare(b.concept.name, "ko"))
    .map(({ concept }) => concept);
}

export function lineColorOf(concept: Pick<ConceptRef, "building_slug">): string {
  return lineOf(concept.building_slug).color;
}
