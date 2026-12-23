import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type LibrarySearchResult = components["schemas"]["LibrarySearchResult"];
export type LibrarySearchResponse = components["schemas"]["LibrarySearchResponse"];
export type LibraryBuildingDocs = components["schemas"]["LibraryBuildingDocs"];
export type LibraryDocSummary = components["schemas"]["LibraryDocSummary"];
export type LibraryDoc = components["schemas"]["LibraryDoc"];

/** `GET /library/search` — 실험 문서의 절과 위키백과 개념 요약을 함께 찾는다. */
export async function searchLibrary(
  query: string,
  buildingSlug: string | null = null,
): Promise<LibrarySearchResponse> {
  const params: Record<string, string> = { q: query };
  if (buildingSlug) params.building_slug = buildingSlug;
  const res = await apiClient.get<ApiEnvelope<LibrarySearchResponse>>("/library/search", {
    params,
  });
  return unwrap(res).data;
}

/** `GET /library/docs` — 공개 문서가 있는 건물과 문서 목록. */
export async function getLibraryIndex(): Promise<LibraryBuildingDocs[]> {
  const res =
    await apiClient.get<ApiEnvelope<components["schemas"]["LibraryDocIndex"]>>("/library/docs");
  return unwrap(res).data.buildings;
}

export async function getLibraryDoc(slug: string): Promise<LibraryDoc> {
  const res = await apiClient.get<ApiEnvelope<LibraryDoc>>(
    `/library/docs/${encodeURIComponent(slug)}`,
  );
  return unwrap(res).data;
}
