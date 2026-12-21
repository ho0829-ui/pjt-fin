import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type GbEvent = components["schemas"]["GbEvent"];
export type GbEventList = components["schemas"]["GbEventList"];
export type GbEventStatus = components["schemas"]["StatusEnum"];

export async function getGoldenBellEvents(signal?: AbortSignal): Promise<GbEvent[]> {
  const res = await apiClient.get<ApiEnvelope<GbEventList>>("/golden-bell/events", {
    signal,
  });
  return unwrap(res).data.events;
}
