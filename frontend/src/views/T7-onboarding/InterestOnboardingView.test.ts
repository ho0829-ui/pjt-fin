import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import * as recApi from "@/api/recommendations";
import { OPEN_LABS } from "@/constants/labs";
import { useAuthStore } from "@/stores/auth";

import InterestOnboardingView from "./InterestOnboardingView.vue";

vi.mock("@/api/recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/recommendations")>();
  return { ...actual, putInterests: vi.fn() };
});

const putInterests = vi.mocked(recApi.putInterests);

const savedResponse = {
  preferred_buildings: [],
  goal: "interview" as const,
  level: "beginner" as const,
  updated_at: "2026-12-21T00:00:00Z",
};

// 저장에 성공하면 화면이 0.8초 뒤 이동한다. 화면을 남긴 채 끝내면 jsdom이 닫힌 뒤 라우터가 움직여
// `history is not defined`가 나므로, 테스트마다 화면을 내려 타이머를 정리한다.
const mounted = new Set<VueWrapper>();

type AuthMode = "authenticated" | "anonymous" | "pending";

async function mountT7(
  path = "/campus/terminal/onboarding",
  authenticated: boolean | AuthMode = true,
) {
  const mode: AuthMode =
    authenticated === true
      ? "authenticated"
      : authenticated === false
        ? "anonymous"
        : authenticated;
  const pinia = createPinia();
  setActivePinia(pinia);
  if (mode === "anonymous") {
    // 세션 복구가 실패로 끝난 비로그인 상태(initialized = true)
    const prevAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async () => {
      throw new ApiError({ status: 401, code: "AUTH_REQUIRED", message: "없음" });
    };
    try {
      await useAuthStore().restoreSession();
    } finally {
      apiClient.defaults.adapter = prevAdapter;
    }
  }
  if (mode === "authenticated") {
    useAuthStore().setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "t7@example.com",
        nickname: "문답테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  }
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/onboarding", name: "T7", component: InterestOnboardingView },
      { path: "/campus", name: "S10", component: stub },
      { path: "/labs/:slug", name: "S12", component: stub },
      { path: "/login", name: "S02", component: stub },
    ],
  });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(InterestOnboardingView, {
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  mounted.add(wrapper);
  await flushPromises();
  return { wrapper, router };
}

type Wrapper = Awaited<ReturnType<typeof mountT7>>["wrapper"];

const q = (w: Wrapper, id: string) => w.find(`[data-testid='${id}']`);

async function pick(w: Wrapper, id: string) {
  await w.find(`[data-testid='${id}'] input`).setValue(true);
}

async function answerAll(w: Wrapper, labs: string[] = []) {
  for (const slug of labs) await pick(w, `t7-lab-${slug}`);
  await q(w, "t7-next").trigger("click");
  await pick(w, "t7-goal-interview");
  await q(w, "t7-next").trigger("click");
  await pick(w, "t7-level-beginner");
}

describe("T7 InterestOnboardingView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useRealTimers();
    putInterests.mockResolvedValue(savedResponse);
  });

  afterEach(() => {
    mounted.forEach((wrapper) => wrapper.unmount());
    mounted.clear();
    document.body.innerHTML = "";
  });

  it("shows a login prompt for anonymous users and never saves", async () => {
    const { wrapper, router } = await mountT7("/campus/terminal/onboarding?next=/labs/os", false);
    expect(q(wrapper, "t7-anon").exists()).toBe(true);
    expect(q(wrapper, "t7-step-title").exists()).toBe(false);
    const target = router.resolve(q(wrapper, "t7-login-link").attributes("href") ?? "");
    expect(target.path).toBe("/login");
    expect(target.query.redirect).toBe("/campus/terminal/onboarding?next=/labs/os");
    expect(q(wrapper, "t7-browse").attributes("href")).toBe("/campus");
    expect(putInterests).not.toHaveBeenCalled();
  });

  it("requires goal and level but allows zero labs, keeping answers when going back", async () => {
    const { wrapper } = await mountT7();
    expect(q(wrapper, "t7-progress").attributes("role")).toBe("status");
    expect(q(wrapper, "t7-progress").find(".visually-hidden").text()).toBe("3단계 중 1단계");
    expect(q(wrapper, "t7-lab-summary").text()).toContain("아직 모르겠어요");
    expect(q(wrapper, "t7-next").attributes("disabled")).toBeUndefined();

    await q(wrapper, "t7-next").trigger("click");
    expect(q(wrapper, "t7-next").attributes("disabled")).toBeDefined();
    await pick(wrapper, "t7-goal-project");
    expect(q(wrapper, "t7-next").attributes("disabled")).toBeUndefined();

    await q(wrapper, "t7-next").trigger("click");
    expect(q(wrapper, "t7-save").attributes("disabled")).toBeDefined();

    await q(wrapper, "t7-prev").trigger("click");
    expect(
      (wrapper.find("[data-testid='t7-goal-project'] input").element as HTMLInputElement).checked,
    ).toBe(true);
  });

  it("sends deduplicated buildings in display order with goal and level", async () => {
    const { wrapper } = await mountT7();
    await pick(wrapper, "t7-lab-ds");
    await pick(wrapper, "t7-lab-os");
    await pick(wrapper, "t7-lab-network");
    await wrapper.find("[data-testid='t7-lab-network'] input").setValue(false);
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(putInterests).toHaveBeenCalledWith({
      preferred_buildings: ["os", "ds"],
      goal: "interview",
      level: "beginner",
    });
  });

  it.each([
    ["/campus/terminal/onboarding?next=/labs/os", "/labs/os"],
    ["/campus/terminal/onboarding", "/campus"],
    ["/campus/terminal/onboarding?next=//evil.example", "/campus"],
    ["/campus/terminal/onboarding?next=https://evil.example", "/campus"],
  ])("after saving from %s goes to %s", async (path, expected) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { wrapper, router } = await mountT7(path);
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(q(wrapper, "t7-done").text()).toContain("추천 준비가 끝났어요");
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(router.currentRoute.value.path).toBe(expected);
    vi.useRealTimers();
  });

  it("shows 400 details under the matching question and jumps to it", async () => {
    putInterests.mockRejectedValueOnce(
      new ApiError({
        status: 400,
        code: "VALIDATION_FAILED",
        message: "x",
        details: { preferred_buildings: ["운영 중인 연구동만 선택할 수 있어요: os"] },
      }),
    );
    const { wrapper } = await mountT7();
    await answerAll(wrapper, ["os"]);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(q(wrapper, "t7-step-1").exists()).toBe(true);
    expect(q(wrapper, "t7-field-error").text()).toContain("운영 중인 연구동만");
  });

  it("shows a nested 400 detail message, falling back to the error message", async () => {
    putInterests.mockRejectedValueOnce(
      new ApiError({
        status: 400,
        code: "VALIDATION_FAILED",
        message: "입력값을 확인해 주세요.",
        details: { preferred_buildings: { "0": ["올바른 연구동이 아니에요"] }, goal: {} },
      }),
    );
    const { wrapper } = await mountT7();
    await answerAll(wrapper, ["os"]);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(q(wrapper, "t7-step-1").exists()).toBe(true);
    expect(q(wrapper, "t7-field-error").text()).toBe("올바른 연구동이 아니에요");
    await q(wrapper, "t7-next").trigger("click");
    expect(q(wrapper, "t7-field-error").text()).toBe("입력값을 확인해 주세요.");
  });

  it("switches to the login prompt on 401", async () => {
    putInterests.mockRejectedValueOnce(
      new ApiError({ status: 401, code: "AUTH_REQUIRED", message: "x" }),
    );
    const { wrapper } = await mountT7();
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(q(wrapper, "t7-anon").exists()).toBe(true);
  });

  it("retries a failed save with the same body", async () => {
    putInterests
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }))
      .mockResolvedValueOnce(savedResponse);
    const { wrapper } = await mountT7();
    await answerAll(wrapper, ["db"]);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    expect(q(wrapper, "t7-error").exists()).toBe(true);

    await wrapper.find("[data-testid='t7-error'] button").trigger("click");
    await flushPromises();
    expect(putInterests).toHaveBeenCalledTimes(2);
    expect(putInterests.mock.calls[1]![0]).toEqual(putInterests.mock.calls[0]![0]);
    expect(q(wrapper, "t7-done").exists()).toBe(true);
  });

  it("offers 'later' under the save error", async () => {
    putInterests.mockRejectedValueOnce(
      new ApiError({ status: 0, code: "NETWORK_ERROR", message: "x" }),
    );
    const { wrapper, router } = await mountT7("/campus/terminal/onboarding?next=/labs/db");
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    await flushPromises();
    await q(wrapper, "t7-error-later").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/labs/db");
  });

  it("disables 'later' while saving", async () => {
    let resolveSave!: (v: typeof savedResponse) => void;
    putInterests.mockReturnValueOnce(
      new Promise((res) => {
        resolveSave = res;
      }),
    );
    const { wrapper, router } = await mountT7();
    const push = vi.spyOn(router, "push");
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    expect(q(wrapper, "t7-later").attributes("disabled")).toBeDefined();
    await q(wrapper, "t7-later").trigger("click");
    expect(push).not.toHaveBeenCalled();
    resolveSave(savedResponse);
    await flushPromises();
  });

  it("does not navigate when the save finishes after leaving the screen", async () => {
    vi.useFakeTimers();
    let resolveSave!: (v: typeof savedResponse) => void;
    putInterests.mockReturnValueOnce(
      new Promise((res) => {
        resolveSave = res;
      }),
    );
    const { wrapper, router } = await mountT7();
    const push = vi.spyOn(router, "push");
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    wrapper.unmount();
    mounted.delete(wrapper);
    resolveSave(savedResponse);
    await flushPromises();
    vi.advanceTimersByTime(5000);
    await flushPromises();
    expect(push).not.toHaveBeenCalled();
  });

  it("waits for the session check instead of flashing the login prompt", async () => {
    const { wrapper } = await mountT7("/campus/terminal/onboarding", "pending");
    expect(q(wrapper, "t7-auth-loading").exists()).toBe(true);
    expect(q(wrapper, "t7-anon").exists()).toBe(false);
    expect(q(wrapper, "t7-step-title").exists()).toBe(false);

    useAuthStore().setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "t7@example.com",
        nickname: "문답테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
    await flushPromises();
    expect(q(wrapper, "t7-auth-loading").exists()).toBe(false);
    expect(q(wrapper, "t7-step-title").exists()).toBe(true);
  });

  it("ignores repeat clicks while saving", async () => {
    let resolveSave!: (v: typeof savedResponse) => void;
    putInterests.mockReturnValueOnce(
      new Promise((res) => {
        resolveSave = res;
      }),
    );
    const { wrapper } = await mountT7();
    await answerAll(wrapper);
    await q(wrapper, "t7-save").trigger("click");
    await q(wrapper, "t7-save").trigger("click");
    expect(q(wrapper, "t7-save").attributes("disabled")).toBeDefined();
    expect(putInterests).toHaveBeenCalledTimes(1);
    resolveSave(savedResponse);
    await flushPromises();
  });

  it("'later' leaves without saving", async () => {
    const { wrapper, router } = await mountT7("/campus/terminal/onboarding?next=/labs/db");
    await q(wrapper, "t7-later").trigger("click");
    await flushPromises();
    expect(putInterests).not.toHaveBeenCalled();
    expect(router.currentRoute.value.path).toBe("/labs/db");
  });

  it("moves focus to the step title and labels selections with text", async () => {
    const { wrapper } = await mountT7();
    await pick(wrapper, "t7-lab-os");
    expect(q(wrapper, "t7-lab-os").text()).toContain("선택됨");
    await q(wrapper, "t7-next").trigger("click");
    await flushPromises();
    expect(document.activeElement).toBe(q(wrapper, "t7-step-title").element);
    expect(q(wrapper, "t7-step-2").attributes("role")).toBe("radiogroup");
    await pick(wrapper, "t7-goal-fundamentals");
    expect(q(wrapper, "t7-goal-fundamentals").text()).toContain("선택됨");
  });
});

describe("constants/labs", () => {
  it("matches the open labs in content/_buildings.yaml", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const yaml = readFileSync(resolve(here, "../../../../content/_buildings.yaml"), "utf-8");
    const re = /\{\s*slug:\s*([\w-]+),\s*kind:\s*lab,\s*name:\s*([^,]+),\s*status:\s*open\b/g;
    const open = [...yaml.matchAll(re)].map((m) => ({ slug: m[1], name: m[2]!.trim() }));
    expect(open.length).toBeGreaterThan(0);
    expect(OPEN_LABS.map(({ slug, name }) => ({ slug, name }))).toEqual(open);
  });
});
