import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type SubmissionGalleryItem = components["schemas"]["SubmissionGalleryItem"];
export type SubmissionLikeResult = components["schemas"]["SubmissionLikeResult"];

export type GallerySort = "latest" | "likes";

export const SUBMISSION_TYPE_KEYS = [
  "cpu_scheduler",
  "url_journey",
  "db_index",
  "hash_table",
] as const;
export type SubmissionTypeKey = (typeof SUBMISSION_TYPE_KEYS)[number];

export interface GalleryQuery {
  sort?: GallerySort;
  typeKey?: SubmissionTypeKey | null;
  cursor?: string | null;
  limit?: number;
}

export interface GalleryPage {
  submissions: SubmissionGalleryItem[];
  nextCursor: string | null;
}

export async function getGallerySubmissions(query: GalleryQuery = {}): Promise<GalleryPage> {
  const params: Record<string, string | number> = {};
  if (query.sort) params.sort = query.sort;
  if (query.typeKey) params.type_key = query.typeKey;
  if (query.cursor) params.cursor = query.cursor;
  if (query.limit !== undefined) params.limit = query.limit;
  const res = await apiClient.get<ApiEnvelope<{ submissions: SubmissionGalleryItem[] }>>(
    "/submissions",
    { params },
  );
  const body = unwrap(res);
  const nextCursor = typeof body.meta?.next_cursor === "string" ? body.meta.next_cursor : null;
  return { submissions: body.data.submissions, nextCursor };
}

export async function likeSubmission(submissionId: number): Promise<SubmissionLikeResult> {
  const res = await apiClient.post<ApiEnvelope<SubmissionLikeResult>>(
    `/submissions/${submissionId}/like`,
  );
  return unwrap(res).data;
}

export async function unlikeSubmission(submissionId: number): Promise<void> {
  await apiClient.delete(`/submissions/${submissionId}/like`);
}
