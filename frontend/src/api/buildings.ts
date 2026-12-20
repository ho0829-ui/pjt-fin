import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type BuildingDetail = components["schemas"]["BuildingDetail"];
export type BuildingExperimentItem = components["schemas"]["BuildingExperimentItem"];
export type BuildingConceptSummary = components["schemas"]["BuildingConceptSummary"];

export async function getBuilding(slug: string): Promise<BuildingDetail> {
  const res = await apiClient.get<ApiEnvelope<BuildingDetail>>(
    `/buildings/${encodeURIComponent(slug)}`,
  );
  return unwrap(res).data;
}
