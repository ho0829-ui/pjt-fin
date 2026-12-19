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
