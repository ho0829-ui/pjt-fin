/** 관리자 화면 테스트 공용 도구(테스트 파일에서만 가져다 쓴다). */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import type { Component } from "vue";
import { createMemoryHistory, type Router } from "vue-router";

import type { AdminSubmission } from "@/api/admin";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";

export type AdminTestSession = "admin" | "user" | "anon" | "checking";

/** jsdom에는 모달 dialog 동작이 없어 열림 상태만 흉내 낸다. */
export function installDialog(): void {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
}

export async function mountAdmin(
  component: Component,
  path: string,
  session: AdminTestSession = "admin",
): Promise<{ wrapper: VueWrapper; router: Router }> {
  installDialog();
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (session === "anon") auth.initialized = true;
  if (session === "admin" || session === "user") {
    auth.setSession({
      access_token: "test-access",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "admin@example.com",
        nickname: "검수자",
        role: session,
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-01T00:00:00Z",
      },
    });
  }
  const router = createCampusRouter(createMemoryHistory());
  await router.push(path);
  const wrapper = mount(component, {
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}

export function makeSubmission(overrides: Partial<AdminSubmission> = {}): AdminSubmission {
  return {
    id: 5,
    title: "퀀텀 1의 함정",
    abstract: "퀀텀을 1로 줄여 봤어요.",
    type_key: "cpu_scheduler",
    config: { algorithm: "RR", quantum: 1, context_switch: 2 },
    status: "reviewing",
    review_note: "",
    post_id: null,
    author: { nickname: "제출자" },
    like_count: 0,
    created_at: "2026-12-22T03:00:00Z",
    updated_at: "2026-12-22T03:00:00.123456Z",
    ...overrides,
  };
}
