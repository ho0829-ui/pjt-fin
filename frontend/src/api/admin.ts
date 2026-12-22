import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { CursorPage } from "./myLab";
import type { components } from "./schema";

// --- A2 학회 검수 ---

export type AdminSubmission = components["schemas"]["AdminSubmission"];
export type SubmissionReviewRequest = components["schemas"]["AdminSubmissionReviewRequest"];

export const REVIEW_STATUSES = ["reviewing", "accepted", "rejected"] as const;
export type ReviewStatus = (typeof REVIEW_STATUSES)[number];
export type ReviewDecision = Exclude<ReviewStatus, "reviewing">;

function nextCursorOf(meta: Record<string, unknown> | undefined): string | null {
  return typeof meta?.next_cursor === "string" ? meta.next_cursor : null;
}

export async function getAdminSubmissions(query: {
  status: ReviewStatus;
  cursor?: string | null;
}): Promise<CursorPage<AdminSubmission>> {
  const params: Record<string, string> = { status: query.status };
  if (query.cursor) params.cursor = query.cursor;
  const res = await apiClient.get<ApiEnvelope<{ submissions: AdminSubmission[] }>>(
    "/admin/submissions",
    { params },
  );
  const body = unwrap(res);
  return { items: body.data.submissions, nextCursor: nextCursorOf(body.meta) };
}

/** 검수 결과를 저장한다. 그사이 처리됐거나 내용이 바뀌었으면 409가 온다. */
export async function reviewSubmission(
  submissionId: number,
  payload: SubmissionReviewRequest,
): Promise<AdminSubmission> {
  const res = await apiClient.patch<ApiEnvelope<AdminSubmission>>(
    `/admin/submissions/${submissionId}`,
    payload,
  );
  return unwrap(res).data;
}
