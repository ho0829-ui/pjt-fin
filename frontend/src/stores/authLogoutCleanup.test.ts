import { AxiosHeaders } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { apiClient } from "@/api/client";
import { useAuthStore } from "@/stores/auth";
import { S27_HANDOFF_STORAGE_KEY } from "@/stores/experimentHandoffKey";

const handoffModule = vi.hoisted(() => ({ requested: false }));

// 배포로 파일 이름이 바뀌었거나 네트워크가 끊겨 저장소 파일을 받지 못하는 상황
vi.mock("@/stores/experimentHandoff", () => {
  handoffModule.requested = true;
  throw new Error("chunk load failed");
});

const originalAdapter = apiClient.defaults.adapter;

beforeEach(() => {
  setActivePinia(createPinia());
  sessionStorage.clear();
});

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
  sessionStorage.clear();
});

it("로그아웃은 다른 파일을 내려받지 않고 저장소의 질문 첨부를 지운다", async () => {
  apiClient.defaults.adapter = async (config) => ({
    status: 204,
    statusText: "",
    data: "",
    headers: new AxiosHeaders(),
    config,
  });
  const auth = useAuthStore();
  auth.setSession({
    access_token: "memory-only-token",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 7,
      email: "user@example.com",
      nickname: "테스터",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
    },
  });
  sessionStorage.setItem(S27_HANDOFF_STORAGE_KEY, "{}");

  await auth.logout();

  expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  expect(handoffModule.requested).toBe(false);
});
