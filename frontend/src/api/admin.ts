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

// --- A3 콘텐츠·데이터 동기화 ---

export type ContentSyncStatus = components["schemas"]["ContentSyncStatus"];
export type ContentSyncAccepted = components["schemas"]["ContentSyncAccepted"];

export async function getContentSyncStatus(): Promise<ContentSyncStatus> {
  const res = await apiClient.get<ApiEnvelope<ContentSyncStatus>>("/admin/content/sync");
  return unwrap(res).data;
}

/** 바뀐 콘텐츠만 다시 넣는 작업을 맡긴다. 끝났는지는 상태를 다시 읽어 안다. */
export async function startContentSync(): Promise<ContentSyncAccepted> {
  const res = await apiClient.post<ApiEnvelope<ContentSyncAccepted>>("/admin/content/sync", {
    force: false,
  });
  return unwrap(res).data;
}

// --- A4 AI 연결 상태 ---

export type AiCheck = components["schemas"]["AdminAiCheck"];
export type AiCheckItem = components["schemas"]["LlmCheckItem"];
export type AiMode = AiCheck["ai_mode"];

/** 실제 AI 모드에서는 한 번에 GMS를 최대 5번 부른다. 사람이 눌렀을 때만 쓴다. */
export async function runAiCheck(): Promise<AiCheck> {
  const res = await apiClient.get<ApiEnvelope<AiCheck>>("/admin/ai/check");
  return unwrap(res).data;
}

// --- A1 골든벨 회차 ---

export type GbEvent = components["schemas"]["GbEvent"];
export type GbAdminEvent = components["schemas"]["GbAdminEvent"];
export type GbPoolQuestion = components["schemas"]["GbPoolQuestion"];
export type GbCreateEventRequest = components["schemas"]["GbCreateEventRequest"];

export async function getAdminGbEvents(cursor: string | null = null): Promise<CursorPage<GbEvent>> {
  const res = await apiClient.get<ApiEnvelope<{ events: GbEvent[] }>>("/admin/golden-bell/events", {
    params: cursor ? { cursor } : {},
  });
  const body = unwrap(res);
  return { items: body.data.events, nextCursor: nextCursorOf(body.meta) };
}

export async function getAdminGbEvent(eventId: number): Promise<GbAdminEvent> {
  const res = await apiClient.get<ApiEnvelope<GbAdminEvent>>(
    `/admin/golden-bell/events/${eventId}`,
  );
  return unwrap(res).data;
}

export async function createGbEvent(payload: GbCreateEventRequest): Promise<GbAdminEvent> {
  const res = await apiClient.post<ApiEnvelope<GbAdminEvent>>("/admin/golden-bell/events", payload);
  return unwrap(res).data;
}

export async function getGbQuestionPool(query: {
  building?: string | null;
  cursor?: string | null;
}): Promise<CursorPage<GbPoolQuestion>> {
  const params: Record<string, string> = {};
  if (query.building) params.building_slug = query.building;
  if (query.cursor) params.cursor = query.cursor;
  const res = await apiClient.get<ApiEnvelope<{ questions: GbPoolQuestion[] }>>(
    "/admin/golden-bell/questions",
    { params },
  );
  const body = unwrap(res);
  return { items: body.data.questions, nextCursor: nextCursorOf(body.meta) };
}
