import type { LocationQuery, LocationQueryRaw } from "vue-router";

import { SUBMISSION_TYPE_KEYS, type GallerySort, type SubmissionTypeKey } from "@/api/conference";
import type { BuildingSlug } from "@/styles/tokens";

export interface TypeFilterMeta {
  key: SubmissionTypeKey;
  label: string;
  building: BuildingSlug;
}

/** 필터 칩 순서·이름·배지 색(해당 연구동 토큰). */
export const TYPE_FILTERS: readonly TypeFilterMeta[] = [
  { key: "cpu_scheduler", label: "CPU 스케줄링", building: "os" },
  { key: "url_journey", label: "URL 여행", building: "network" },
  { key: "db_index", label: "인덱스", building: "db" },
  { key: "hash_table", label: "해시 테이블", building: "ds" },
];

export function typeMeta(typeKey: string): TypeFilterMeta | null {
  return TYPE_FILTERS.find((t) => t.key === typeKey) ?? null;
}

function firstString(value: LocationQuery[string]): string | null {
  const v = Array.isArray(value) ? value[0] : value;
  return typeof v === "string" ? v : null;
}

export function parseSort(query: LocationQuery): GallerySort {
  return firstString(query.sort) === "likes" ? "likes" : "latest";
}

export function parseType(query: LocationQuery): SubmissionTypeKey | null {
  const v = firstString(query.type);
  return v && (SUBMISSION_TYPE_KEYS as readonly string[]).includes(v)
    ? (v as SubmissionTypeKey)
    : null;
}

/** 기본값(최신 순·전체)은 URL에 쓰지 않는다. */
export function buildGalleryQuery(
  sort: GallerySort,
  type: SubmissionTypeKey | null,
): LocationQueryRaw {
  const query: LocationQueryRaw = {};
  if (sort !== "latest") query.sort = sort;
  if (type) query.type = type;
  return query;
}

export function abstractExcerpt(text: string, max = 120): string {
  return text.length > max ? `${text.slice(0, max).trimEnd()}…` : text;
}
