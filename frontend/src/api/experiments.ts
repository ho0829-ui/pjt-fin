import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type ExperimentDetail = components["schemas"]["ExperimentDetail"];
export type ExperimentSourceItem = components["schemas"]["ExperimentSourceItem"];
export type ExperimentMisconceptionPublic = components["schemas"]["ExperimentMisconceptionPublic"];
export type LabConceptSummary = components["schemas"]["LabConceptSummary"];
export type ExperimentQuestionsResponse = components["schemas"]["ExperimentQuestionsResponse"];
export type QuestionPublicItem = components["schemas"]["QuestionPublicItem"];
export type ExperimentProgress = components["schemas"]["ExperimentProgress"];
export type ExperimentProgressUpdate = components["schemas"]["ExperimentProgressUpdate"];
export type QuestionHintResponse = components["schemas"]["QuestionHintResponse"];
export type QuestionAttemptRequest = components["schemas"]["QuestionAttemptRequest"];
export type QuestionAttemptResult = components["schemas"]["QuestionAttemptResult"];
export type QuizKind = components["schemas"]["KindEnum"];
export type QuizContext = components["schemas"]["ContextEnum"];
export type MyAttemptItem = components["schemas"]["MyAttemptItem"];
export type MyProgressItem = components["schemas"]["MyProgressItem"];
export type MyProgressResponse = components["schemas"]["MyProgressResponse"];

export interface MyAttemptsQuery {
  experiment_slug?: string;
  limit?: number;
  cursor?: string;
}

export interface MyAttemptsPage {
  attempts: MyAttemptItem[];
  nextCursor: string | null;
}

export async function getExperimentDetail(slug: string): Promise<ExperimentDetail> {
  const res = await apiClient.get<ApiEnvelope<ExperimentDetail>>(
    `/experiments/${encodeURIComponent(slug)}`,
  );
  return unwrap(res).data;
}

export async function getExperimentQuestions(slug: string): Promise<QuestionPublicItem[]> {
  const res = await apiClient.get<ApiEnvelope<ExperimentQuestionsResponse>>(
    `/experiments/${encodeURIComponent(slug)}/questions`,
  );
  return unwrap(res).data.questions;
}

export async function getExperimentProgress(slug: string): Promise<ExperimentProgress> {
  const res = await apiClient.get<ApiEnvelope<ExperimentProgress>>(
    `/experiments/${encodeURIComponent(slug)}/progress`,
  );
  return unwrap(res).data;
}

export async function putExperimentProgress(
  slug: string,
  payload: ExperimentProgressUpdate,
): Promise<ExperimentProgress> {
  const res = await apiClient.put<ApiEnvelope<ExperimentProgress>>(
    `/experiments/${encodeURIComponent(slug)}/progress`,
    payload,
  );
  return unwrap(res).data;
}

export async function getQuestionHint(
  questionId: number,
  level: 1 | 2 | 3,
): Promise<QuestionHintResponse> {
  const res = await apiClient.get<ApiEnvelope<QuestionHintResponse>>(
    `/questions/${questionId}/hints/${level}`,
  );
  return unwrap(res).data;
}

export async function submitQuestionAttempt(
  questionId: number,
  payload: QuestionAttemptRequest,
): Promise<QuestionAttemptResult> {
  const res = await apiClient.post<ApiEnvelope<QuestionAttemptResult>>(
    `/questions/${questionId}/attempts`,
    payload,
  );
  return unwrap(res).data;
}

export async function getMyAttempts(params: MyAttemptsQuery = {}): Promise<MyAttemptsPage> {
  const query: Record<string, string | number> = {};
  if (params.experiment_slug) {
    query.experiment_slug = params.experiment_slug;
  }
  if (params.limit !== undefined) {
    query.limit = params.limit;
  }
  if (params.cursor) {
    query.cursor = params.cursor;
  }
  const res = await apiClient.get<ApiEnvelope<{ attempts: MyAttemptItem[] }>>("/me/attempts", {
    params: query,
  });
  const body = unwrap(res);
  const nextCursor = typeof body.meta?.next_cursor === "string" ? body.meta.next_cursor : null;
  return {
    attempts: body.data.attempts,
    nextCursor,
  };
}

export async function getMyProgress(buildingSlug?: string): Promise<MyProgressItem[]> {
  const params: Record<string, string> = {};
  if (buildingSlug) {
    params.building_slug = buildingSlug;
  }
  const res = await apiClient.get<ApiEnvelope<MyProgressResponse>>("/me/progress", {
    params,
  });
  return unwrap(res).data.progress;
}
