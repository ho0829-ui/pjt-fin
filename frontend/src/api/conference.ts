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

// --- S30 연구원 프로필·팔로우 ---

export type ResearcherProfile = components["schemas"]["ResearcherProfile"];
export type FollowResult = components["schemas"]["FollowResult"];
export type LoungePostListItem = components["schemas"]["PostListItem"];

function researcherPath(nickname: string): string {
  return `/researchers/${encodeURIComponent(nickname)}`;
}

export async function getResearcherProfile(nickname: string): Promise<ResearcherProfile> {
  const res = await apiClient.get<ApiEnvelope<ResearcherProfile>>(researcherPath(nickname));
  return unwrap(res).data;
}

export async function followResearcher(nickname: string): Promise<FollowResult> {
  const res = await apiClient.post<ApiEnvelope<FollowResult>>(`${researcherPath(nickname)}/follow`);
  return unwrap(res).data;
}

export async function unfollowResearcher(nickname: string): Promise<void> {
  await apiClient.delete(`${researcherPath(nickname)}/follow`);
}

/** 라운지 글 목록(A 소유 API)에서 작성자 글 최근 n개. 응답은 `{posts: [...]}` 또는 배열. */
export async function getPostsByAuthor(nickname: string, limit = 5): Promise<LoungePostListItem[]> {
  const res = await apiClient.get<
    ApiEnvelope<{ posts: LoungePostListItem[] } | LoungePostListItem[]>
  >("/posts", { params: { author: nickname, limit } });
  const data = unwrap(res).data;
  const posts = Array.isArray(data) ? data : (data?.posts ?? []);
  return posts.slice(0, limit);
}
