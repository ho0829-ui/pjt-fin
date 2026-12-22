import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type MyLabSummary = components["schemas"]["MyLabSummary"];
export type MyLabBuildingProgress = components["schemas"]["MyLabBuildingProgress"];
export type MyLabRecentExperiment = components["schemas"]["MyLabRecentExperiment"];
export type MyLabWeakConcept = components["schemas"]["MyLabWeakConcept"];
export type MyAttemptItem = components["schemas"]["MyAttemptItem"];
export type MySubmissionItem = components["schemas"]["MySubmissionItem"];
export type SubmissionStatus = components["schemas"]["SubmissionStatusEnum"];
export type FollowResearcherItem = components["schemas"]["FollowResearcherItem"];
export type MyPostItem = components["schemas"]["PostListItem"];

export interface CursorPage<T> {
  items: T[];
  nextCursor: string | null;
}

export interface CursorQuery {
  cursor?: string | null;
  limit?: number;
}

export interface MyAttemptsQuery extends CursorQuery {
  isCorrect?: boolean | null;
}

export type FollowDirection = "following" | "followers";

const DEFAULT_LIMIT = 20;

function cursorParams(query: CursorQuery): Record<string, string | number> {
  const params: Record<string, string | number> = { limit: query.limit ?? DEFAULT_LIMIT };
  if (query.cursor) params.cursor = query.cursor;
  return params;
}

function nextCursorOf(meta: Record<string, unknown> | undefined): string | null {
  return typeof meta?.next_cursor === "string" ? meta.next_cursor : null;
}

/** 커서 목록 응답은 `{data: {<key>: [...]}}`가 기본이고, 배열 그대로 오는 경우도 받아 준다. */
function listOf<T>(data: unknown, key: string): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === "object") {
    const list = (data as Record<string, unknown>)[key];
    if (Array.isArray(list)) return list as T[];
  }
  return [];
}

async function getCursorPage<T>(
  path: string,
  key: string,
  params: Record<string, string | number | boolean>,
): Promise<CursorPage<T>> {
  const res = await apiClient.get<ApiEnvelope<unknown>>(path, { params });
  const body = unwrap(res);
  return { items: listOf<T>(body.data, key), nextCursor: nextCursorOf(body.meta) };
}

export async function getMyLabSummary(): Promise<MyLabSummary> {
  const res = await apiClient.get<ApiEnvelope<MyLabSummary>>("/me/lab");
  return unwrap(res).data;
}

export function getMyAttemptsPage(query: MyAttemptsQuery = {}): Promise<CursorPage<MyAttemptItem>> {
  const params: Record<string, string | number | boolean> = cursorParams(query);
  if (typeof query.isCorrect === "boolean") params.is_correct = query.isCorrect;
  return getCursorPage<MyAttemptItem>("/me/attempts", "attempts", params);
}

export function getMyPostsPage(query: CursorQuery = {}): Promise<CursorPage<MyPostItem>> {
  return getCursorPage<MyPostItem>("/posts", "posts", { ...cursorParams(query), author: "me" });
}

export function getMySubmissionsPage(
  query: CursorQuery = {},
): Promise<CursorPage<MySubmissionItem>> {
  return getCursorPage<MySubmissionItem>("/me/submissions", "submissions", cursorParams(query));
}

export function getMyFollowPage(
  direction: FollowDirection,
  query: CursorQuery = {},
): Promise<CursorPage<FollowResearcherItem>> {
  return getCursorPage<FollowResearcherItem>(
    `/me/${direction}`,
    "researchers",
    cursorParams(query),
  );
}

export type MyProgressItem = components["schemas"]["MyProgressItem"];

/** `GET /me/progress` — 실험별 진행 상태와 그 실험이 다루는 개념 */
export async function getMyProgress(): Promise<MyProgressItem[]> {
  const res =
    await apiClient.get<ApiEnvelope<components["schemas"]["MyProgressResponse"]>>("/me/progress");
  return unwrap(res).data.progress;
}
