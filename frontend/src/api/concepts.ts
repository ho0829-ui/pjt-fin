import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type ConceptVideoListResponse = components["schemas"]["ConceptVideoListResponse"];
export type ConceptVideoItem = components["schemas"]["ConceptVideoItem"];

export async function getConceptVideos(conceptSlug: string): Promise<ConceptVideoItem[]> {
  const res = await apiClient.get<ApiEnvelope<ConceptVideoListResponse>>(
    `/concepts/${encodeURIComponent(conceptSlug)}/videos`,
  );
  return unwrap(res).data.videos;
}

export type ConceptGraphItem = components["schemas"]["ConceptGraphItem"];
export type ConceptDetail = components["schemas"]["ConceptDetail"];
export type ConceptRef = components["schemas"]["LabConceptRef"];

/** `GET /concepts` — 전체 개념 그래프(T4). 커서 없이 한 번에 온다. */
export async function getConceptGraph(): Promise<ConceptGraphItem[]> {
  const res =
    await apiClient.get<ApiEnvelope<components["schemas"]["ConceptListResponse"]>>("/concepts");
  return unwrap(res).data.concepts;
}

export async function getConceptDetail(conceptSlug: string): Promise<ConceptDetail> {
  const res = await apiClient.get<ApiEnvelope<ConceptDetail>>(
    `/concepts/${encodeURIComponent(conceptSlug)}`,
  );
  return unwrap(res).data;
}
