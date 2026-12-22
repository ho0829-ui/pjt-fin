import type { LocationQuery, LocationQueryRaw } from "vue-router";

import type { LibraryBuildingDocs } from "@/api/library";
import { OPEN_LABS } from "@/constants/labs";

/** `GET /library/search`의 `q` 상한 */
export const SEARCH_MAX_LENGTH = 100;

const SLUG_RE = /^[-a-zA-Z0-9_]+$/;

function firstString(value: LocationQuery[string]): string {
  const first = Array.isArray(value) ? value[0] : value;
  return typeof first === "string" ? first : "";
}

/** 서버와 같은 방식으로 공백을 정리한다. */
export function cleanQuery(raw: string): string {
  const words = raw.trim().replace(/\s+/g, " ");
  return [...words].slice(0, SEARCH_MAX_LENGTH).join("").trimEnd();
}

export function parseQuery(query: LocationQuery): string {
  return cleanQuery(firstString(query.q));
}

export function parseBuilding(query: LocationQuery): string | null {
  const slug = firstString(query.building);
  return SLUG_RE.test(slug) ? slug : null;
}

export function buildLibraryQuery(q: string, building: string | null): LocationQueryRaw {
  const query: LocationQueryRaw = {};
  if (q) query.q = q;
  if (building) query.building = building;
  return query;
}

/** 아직 공개 문서가 없는 연구동의 개념도 결과에 나오므로 목록에 없으면 정해진 이름을 쓴다. */
export function buildingName(slug: string | null, index: LibraryBuildingDocs[]): string | null {
  if (!slug) return null;
  return (
    index.find((building) => building.slug === slug)?.name ??
    OPEN_LABS.find((lab) => lab.slug === slug)?.name ??
    null
  );
}

/** 바깥 링크는 https만 연다. 아니면 null. */
export function httpsUrl(raw: string | null): string | null {
  try {
    const url = new URL(raw ?? "");
    return url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}
