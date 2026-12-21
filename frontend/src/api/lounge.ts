import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type PostCategory = components["schemas"]["CategoryEnum"];
export type PostListItem = components["schemas"]["PostListItem"];
export type PostDetail = components["schemas"]["PostDetail"];
export type PostCreateRequest = components["schemas"]["PostCreate"];
export type PostUpdateRequest = components["schemas"]["PatchedPostUpdate"];
export type LoungeComment = components["schemas"]["Comment"];
export type LikeResult = components["schemas"]["LikeResult"];

type PostListBody = components["schemas"]["PaginatedPostsPostListItemList"];
type CommentListBody = components["schemas"]["PaginatedCommentsCommentList"];

/** 사용자가 직접 고를 수 있는 카테고리(D63). 학회 글은 학회 제출로만 생긴다. */
export const WRITABLE_CATEGORIES = ["question", "free"] as const satisfies readonly PostCategory[];
export type WritableCategory = (typeof WRITABLE_CATEGORIES)[number];

export const POST_CATEGORY_LABELS: Record<PostCategory, string> = {
  question: "질문",
  free: "자유",
  conference: "학회",
};

export function isPostCategory(value: unknown): value is PostCategory {
  return value === "question" || value === "free" || value === "conference";
}

export function isWritableCategory(value: unknown): value is WritableCategory {
  return value === "question" || value === "free";
}

export interface ListPostsQuery {
  category?: PostCategory;
  q?: string;
  /** 닉네임 또는 `me`(로그인 필요) */
  author?: string;
  cursor?: string;
  limit?: number;
}

export interface CursorPage<T> {
  items: T[];
  nextCursor: string | null;
}

function postPath(postId: number): string {
  return `/posts/${encodeURIComponent(String(postId))}`;
}

export async function listPosts(params: ListPostsQuery = {}): Promise<CursorPage<PostListItem>> {
  const query: Record<string, string | number> = {};
  if (params.category) query.category = params.category;
  if (params.q) query.q = params.q;
  if (params.author) query.author = params.author;
  if (params.cursor) query.cursor = params.cursor;
  if (params.limit !== undefined) query.limit = params.limit;

  const res = await apiClient.get<PostListBody>("/posts", { params: query });
  const body = unwrap<PostListBody["data"], PostListBody["meta"]>(res);
  return {
    items: body.data.posts,
    nextCursor: typeof body.meta?.next_cursor === "string" ? body.meta.next_cursor : null,
  };
}

export async function getPost(postId: number): Promise<PostDetail> {
  const res = await apiClient.get<ApiEnvelope<PostDetail>>(postPath(postId));
  return unwrap(res).data;
}

export async function createPost(payload: PostCreateRequest): Promise<PostDetail> {
  const res = await apiClient.post<ApiEnvelope<PostDetail>>("/posts", payload);
  return unwrap(res).data;
}

export async function updatePost(postId: number, payload: PostUpdateRequest): Promise<PostDetail> {
  const res = await apiClient.patch<ApiEnvelope<PostDetail>>(postPath(postId), payload);
  return unwrap(res).data;
}

export async function deletePost(postId: number): Promise<void> {
  await apiClient.delete(postPath(postId));
}

export async function listComments(
  postId: number,
  params: { cursor?: string; limit?: number } = {},
): Promise<CursorPage<LoungeComment>> {
  const query: Record<string, string | number> = {};
  if (params.cursor) query.cursor = params.cursor;
  if (params.limit !== undefined) query.limit = params.limit;

  const res = await apiClient.get<CommentListBody>(`${postPath(postId)}/comments`, {
    params: query,
  });
  const body = unwrap<CommentListBody["data"], CommentListBody["meta"]>(res);
  return {
    items: body.data.comments,
    nextCursor: typeof body.meta?.next_cursor === "string" ? body.meta.next_cursor : null,
  };
}

export async function createComment(
  postId: number,
  payload: { body: string; parent_id?: number | null },
): Promise<LoungeComment> {
  const res = await apiClient.post<ApiEnvelope<LoungeComment>>(
    `${postPath(postId)}/comments`,
    payload,
  );
  return unwrap(res).data;
}

export async function updateComment(commentId: number, body: string): Promise<LoungeComment> {
  const res = await apiClient.patch<ApiEnvelope<LoungeComment>>(
    `/comments/${encodeURIComponent(String(commentId))}`,
    { body },
  );
  return unwrap(res).data;
}

export async function deleteComment(commentId: number): Promise<void> {
  await apiClient.delete(`/comments/${encodeURIComponent(String(commentId))}`);
}

export async function likePost(postId: number): Promise<LikeResult> {
  const res = await apiClient.post<ApiEnvelope<LikeResult>>(`${postPath(postId)}/like`);
  return unwrap(res).data;
}

export async function unlikePost(postId: number): Promise<void> {
  await apiClient.delete(`${postPath(postId)}/like`);
}

export async function acceptComment(postId: number, commentId: number): Promise<PostDetail> {
  const res = await apiClient.put<ApiEnvelope<PostDetail>>(`${postPath(postId)}/accepted-comment`, {
    comment_id: commentId,
  });
  return unwrap(res).data;
}

export async function clearAcceptedComment(postId: number): Promise<void> {
  await apiClient.delete(`${postPath(postId)}/accepted-comment`);
}
