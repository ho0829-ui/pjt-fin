import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type CampusMapBuilding = components["schemas"]["CampusMapBuilding"];
export type CampusMapResponse = components["schemas"]["CampusMapResponse"];

export async function getCampusMap(signal?: AbortSignal): Promise<CampusMapBuilding[]> {
  const res = await apiClient.get<ApiEnvelope<CampusMapResponse>>("/campus/map", {
    signal,
  });
  return unwrap(res).data.buildings;
}
