import type { LibraryBuildingDocs, LibrarySearchResponse } from "@/api/library";

/**
 * 문서를 읽고 뒤로 왔을 때 결과와 스크롤 자리가 바로 살아나도록 마지막 응답만 기억한다.
 * 검색은 IP당 분당 횟수가 정해져 있어 다시 부르지 않는 편이 낫다. 새로고침하면 사라진다.
 */
const KEEP_MS = 5 * 60 * 1000;

interface Kept<T> {
  value: T;
  at: number;
}

let keptSearch: (Kept<LibrarySearchResponse> & { key: string }) | null = null;
let keptIndex: Kept<LibraryBuildingDocs[]> | null = null;

function isFresh(kept: { at: number }): boolean {
  return Date.now() - kept.at < KEEP_MS;
}

function searchKey(q: string, building: string | null): string {
  return JSON.stringify([q, building]);
}

export function keepSearch(q: string, building: string | null, value: LibrarySearchResponse): void {
  keptSearch = { key: searchKey(q, building), value, at: Date.now() };
}

export function recallSearch(q: string, building: string | null): LibrarySearchResponse | null {
  if (!keptSearch || keptSearch.key !== searchKey(q, building) || !isFresh(keptSearch)) return null;
  return keptSearch.value;
}

export function keepIndex(value: LibraryBuildingDocs[]): void {
  keptIndex = { value, at: Date.now() };
}

export function recallIndex(): LibraryBuildingDocs[] | null {
  return keptIndex && isFresh(keptIndex) ? keptIndex.value : null;
}

export function forgetLibrary(): void {
  keptSearch = null;
  keptIndex = null;
}
