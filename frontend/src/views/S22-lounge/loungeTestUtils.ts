/**
 * S22·S26·S27 테스트 공용 도구(테스트 파일에서만 가져다 쓴다).
 */
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from "axios";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import { apiClient } from "@/api/client";
import { ApiError, type ErrorCode } from "@/api/errors";
import type { LoungeComment, PostDetail, PostListItem } from "@/api/lounge";
import { useAuthStore } from "@/stores/auth";

export type AuthMode = "anon" | "user" | "unverified";

const stub = { template: "<div />" };

export function makeListItem(overrides: Partial<PostListItem> = {}): PostListItem {
  return {
    id: 1,
    category: "question",
    title: "RR 퀀텀 질문",
    excerpt: "왜 느려지나요?",
    author: { nickname: "작성자" },
    like_count: 2,
    comment_count: 1,
    view_count: 10,
    has_simulator_state: false,
    is_answered: false,
    created_at: "2026-12-21T03:00:00Z",
    ...overrides,
  };
}

export function makePost(overrides: Partial<PostDetail> = {}): PostDetail {
  return {
    id: 7,
    category: "question",
    title: "RR 퀀텀을 줄이면 왜 느려지나요?",
    body: "퀀텀 2로 돌렸어요.",
    simulator_state: null,
    author: { nickname: "작성자" },
    accepted_comment_id: null,
    like_count: 3,
    comment_count: 0,
    view_count: 5,
    liked_by_me: false,
    is_mine: false,
    created_at: "2026-12-21T03:00:00Z",
    updated_at: "2026-12-21T03:00:00Z",
    ...overrides,
  };
}

export function makeComment(overrides: Partial<LoungeComment> = {}): LoungeComment {
  return {
    id: 100,
    post_id: 7,
    parent_id: null,
    author: { nickname: "댓글러" },
    body: "문맥 교환 때문이에요.",
    is_deleted: false,
    created_at: "2026-12-21T04:00:00Z",
    updated_at: "2026-12-21T04:00:00Z",
    ...overrides,
  };
}

export function apiError(
  status: number,
  code: ErrorCode,
  message = "오류",
  extra: { details?: Record<string, unknown>; retryAfter?: number } = {},
): ApiError {
  return new ApiError({ status, code, message, ...extra });
}

/** 인증 상태를 정하고 `authStore.ready`를 풀어 준다. */
export async function setupAuth(mode: AuthMode, nickname = "작성자"): Promise<Pinia> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (mode === "anon") {
    const original = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      throw new AxiosError("401", "ERR_BAD_REQUEST", config, null, {
        status: 401,
        statusText: "Unauthorized",
        headers: {},
        config: { ...config, headers: new AxiosHeaders() },
        data: { error: { code: "AUTH_REQUIRED", message: "로그인", details: {} } },
      });
    };
    try {
      await auth.restoreSession();
    } finally {
      apiClient.defaults.adapter = original;
    }
  } else {
    auth.setSession({
      access_token: "test-access",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "lounge@example.com",
        nickname,
        role: "user",
        email_verified: mode === "user",
        auth_provider: "local",
        created_at: "2026-12-01T00:00:00Z",
      },
    });
  }
  return pinia;
}

export function makeLoungeRouter(components: {
  list?: unknown;
  detail?: unknown;
  write?: unknown;
}): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/lounge", name: "S22", component: (components.list ?? stub) as never },
      { path: "/lounge/write", name: "S27-write", component: (components.write ?? stub) as never },
      { path: "/lounge/posts/:id", name: "S26", component: (components.detail ?? stub) as never },
      {
        path: "/lounge/posts/:id/edit",
        name: "S27-edit",
        component: (components.write ?? stub) as never,
      },
      { path: "/login", name: "S02", component: stub },
      { path: "/campus", name: "S10", component: stub },
      { path: "/researchers/:nickname", name: "S30", component: stub },
      { path: "/experiments/:slug", name: "S13", component: stub },
    ],
  });
}

export function deferred<T>(): {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
} {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}
