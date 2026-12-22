import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type RecommendationListResponse = components["schemas"]["RecommendationListResponse"];
export type RecommendationItem = components["schemas"]["RecommendationItem"];
export type RecommendedExperiment = components["schemas"]["RecommendedExperiment"];
export type RecommendationClickResponse = components["schemas"]["RecommendationClickResponse"];

export type RecommendationContext = "result" | "home" | "post";

export interface GetRecommendationsParams {
  context: RecommendationContext;
  experiment?: string;
  post?: number;
  limit?: number;
}

export const RECOMMENDATION_DEFAULT_LIMIT = 6;
export const RECOMMENDATION_MAX_LIMIT = 10;

export function clampRecommendationLimit(limit?: number): number {
  if (limit === undefined || !Number.isFinite(limit)) {
    return RECOMMENDATION_DEFAULT_LIMIT;
  }
  const intVal = Math.trunc(limit);
  if (intVal < 1) return 1;
  if (intVal > RECOMMENDATION_MAX_LIMIT) return RECOMMENDATION_MAX_LIMIT;
  return intVal;
}

export async function getRecommendations(
  params: GetRecommendationsParams,
): Promise<RecommendationItem[]> {
  const query: Record<string, string | number> = {
    context: params.context,
    limit: clampRecommendationLimit(params.limit),
  };
  if (params.experiment) {
    query.experiment = params.experiment;
  }
  if (params.post !== undefined && Number.isInteger(params.post) && params.post > 0) {
    query.post = params.post;
  }

  const res = await apiClient.get<ApiEnvelope<RecommendationListResponse>>("/recommendations", {
    params: query,
  });
  return unwrap(res).data.recommendations;
}

export async function recordRecommendationClick(
  logId: number,
): Promise<RecommendationClickResponse> {
  const res = await apiClient.post<ApiEnvelope<RecommendationClickResponse>>(
    `/recommendations/${logId}/clicks`,
  );
  return unwrap(res).data;
}

// --- T7 관심사 문답 ---

export type InterestProfileUpdate = components["schemas"]["InterestProfileUpdate"];
export type InterestProfileResponse = components["schemas"]["InterestProfileResponse"];
export type InterestGoal = components["schemas"]["GoalEnum"];
export type InterestLevel = components["schemas"]["LevelEnum"];

export async function putInterests(
  payload: InterestProfileUpdate,
): Promise<InterestProfileResponse> {
  const res = await apiClient.put<ApiEnvelope<InterestProfileResponse>>("/me/interests", payload);
  return unwrap(res).data;
}
