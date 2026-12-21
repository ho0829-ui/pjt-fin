import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type AdvisorAssignmentDetail = components["schemas"]["AdvisorAssignmentDetail"];
export type AdvisorQuestionItem = components["schemas"]["AdvisorQuestionItem"];

export async function getAdvisorAssignment(assignmentId: number): Promise<AdvisorAssignmentDetail> {
  const res = await apiClient.get<ApiEnvelope<AdvisorAssignmentDetail>>(
    `/advisor/assignments/${assignmentId}`,
  );
  return unwrap(res).data;
}

export type AdvisorAssignmentItem = components["schemas"]["AdvisorAssignmentItem"];
export type AdvisorAssignmentStatus = "assigned" | "done" | "expired";
export type TodayReviewsResponse = components["schemas"]["TodayReviewsResponse"];
export type TodayReviewItem = components["schemas"]["TodayReviewItem"];

export interface AdvisorAssignmentsQuery {
  status?: AdvisorAssignmentStatus;
  cursor?: string;
  limit?: number;
}

export interface AdvisorAssignmentsPage {
  assignments: AdvisorAssignmentItem[];
  nextCursor: string | null;
}

/** `GET /advisor/assignments` — 최신순 커서 페이지(`?status=`로 상태 필터). */
export async function listAdvisorAssignments(
  params: AdvisorAssignmentsQuery = {},
  signal?: AbortSignal,
): Promise<AdvisorAssignmentsPage> {
  const query: Record<string, string | number> = {};
  if (params.status) {
    query.status = params.status;
  }
  if (params.cursor) {
    query.cursor = params.cursor;
  }
  if (params.limit !== undefined) {
    query.limit = params.limit;
  }
  const res = await apiClient.get<
    ApiEnvelope<{ assignments: AdvisorAssignmentItem[] }, { next_cursor?: string | null }>
  >("/advisor/assignments", { params: query, signal });
  const body = unwrap(res);
  const nextCursor = typeof body.meta?.next_cursor === "string" ? body.meta.next_cursor : null;
  return {
    assignments: body.data.assignments,
    nextCursor,
  };
}

/** `PATCH /advisor/assignments/{id}` — 완료 처리(`assigned`·`expired` → `done`, 이미 `done`이면 멱등). */
export async function completeAdvisorAssignment(
  assignmentId: number,
): Promise<AdvisorAssignmentItem> {
  const res = await apiClient.patch<ApiEnvelope<AdvisorAssignmentItem>>(
    `/advisor/assignments/${assignmentId}`,
    { status: "done" },
  );
  return unwrap(res).data;
}

/** `GET /advisor/reviews/today` — 오늘(KST) 복습할 개념(최대 100 + `total`). */
export async function getTodayReviews(signal?: AbortSignal): Promise<TodayReviewsResponse> {
  const res = await apiClient.get<ApiEnvelope<TodayReviewsResponse>>("/advisor/reviews/today", {
    signal,
  });
  return unwrap(res).data;
}
