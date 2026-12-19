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
