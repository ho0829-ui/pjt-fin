import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { ApiError } from "@/api/errors";
import * as goldenBellApi from "@/api/goldenBell";
import { useAuthStore } from "@/stores/auth";

import LandingView from "./LandingView.vue";

vi.mock("@/api/goldenBell", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/goldenBell")>();
  return { ...actual, getGoldenBellEvents: vi.fn() };
});

const eventsMock = vi.mocked(goldenBellApi.getGoldenBellEvents);

function makeEvent(overrides: Partial<goldenBellApi.GbEvent> = {}): goldenBellApi.GbEvent {
  return {
    id: 5,
    title: "12월 CS 골든벨",
    scheduled_at: new Date(Date.now() - 60_000).toISOString(),
    status: "live",
    question_count: 10,
    time_limit_sec: 15,
    participant_count: 12,
    join_url: "http://localhost/golden-bell/5",
    ...overrides,
  };
}

async function mountS01(authState: "anonymous" | "authenticated" | "restoring" = "anonymous") {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (authState === "authenticated") {
    auth.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "s01@example.com",
        nickname: "첫화면",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  } else if (authState === "anonymous") {
    auth.initialized = true;
  }

  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "S01", component: LandingView },
      { path: "/campus", name: "S10", component: stub },
      { path: "/campus/terminal/ta", name: "T2", component: stub },
      { path: "/lounge", name: "S22", component: stub },
      { path: "/login", name: "S02", component: stub },
      { path: "/golden-bell/:eventId", name: "G1-G6", component: stub },
    ],
  });
  await router.push("/");
  await router.isReady();
  const wrapper = mount(LandingView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

beforeEach(() => {
  vi.clearAllMocks();
  eventsMock.mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
});

describe("S01 첫 화면 — 히어로", () => {
  it("서비스 이름·한 줄 소개를 h1과 함께 보여 준다", async () => {
    const { wrapper } = await mountS01();
    expect(wrapper.get("h1").text()).toBe("CS 실험 캠퍼스");
    expect(wrapper.get("[data-testid='s01-tagline']").text()).toContain("시뮬레이터로 CS를");
    expect(wrapper.findAll("h1")).toHaveLength(1);
    expect(wrapper.findAll("h2").map((h) => h.text())).toEqual(["연구원이 하는 일"]);
    expect(wrapper.get("[data-testid='s01-eyebrow']").text()).toContain(
      "AI 기반 인터랙티브 CS 실험 캠퍼스",
    );
  });

  it("비로그인이면 캠퍼스 둘러보기와 로그인 두 버튼", async () => {
    const { wrapper } = await mountS01("anonymous");
    expect(wrapper.get("[data-testid='s01-explore']").attributes("href")).toBe("/campus");
    expect(wrapper.get("[data-testid='s01-login']").attributes("href")).toBe("/login");
    expect(wrapper.find("[data-testid='s01-go-campus']").exists()).toBe(false);
  });

  it("로그인 상태면 캠퍼스로 가기 하나만 보인다", async () => {
    const { wrapper } = await mountS01("authenticated");
    const actions = wrapper.get("[data-testid='s01-actions']");
    expect(actions.findAll("a")).toHaveLength(1);
    expect(wrapper.get("[data-testid='s01-go-campus']").text()).toBe("캠퍼스로 가기");
    expect(wrapper.get("[data-testid='s01-go-campus']").attributes("href")).toBe("/campus");
    expect(wrapper.find("[data-testid='s01-login']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s01-explore']").exists()).toBe(false);
  });

  it("세션 복구 중에는 두 버튼 모두 같은 크기의 숨은 자리만 둔다(문구가 바뀌며 깜빡이지 않게)", async () => {
    const { wrapper } = await mountS01("restoring");
    expect(wrapper.find("[data-testid='s01-login']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s01-explore']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s01-go-campus']").exists()).toBe(false);
    for (const id of ["s01-cta-placeholder", "s01-auth-placeholder"]) {
      const el = wrapper.get(`[data-testid='${id}']`);
      expect(el.attributes("aria-hidden")).toBe("true");
      expect(el.classes()).toContain("invisible");
    }
    expect(wrapper.get("[data-testid='s01-actions']").findAll("a")).toHaveLength(0);
  });

  it("세션 복구가 끝나면 숨은 자리가 실제 버튼으로 바뀐다", async () => {
    const { wrapper } = await mountS01("restoring");
    const auth = useAuthStore();
    auth.initialized = true;
    await flushPromises();
    expect(wrapper.find("[data-testid='s01-cta-placeholder']").exists()).toBe(false);
    expect(wrapper.get("[data-testid='s01-explore']").text()).toBe("캠퍼스 둘러보기");
    expect(wrapper.get("[data-testid='s01-login']").attributes("href")).toBe("/login");
  });
});

describe("S01 핵심 기능 카드", () => {
  it("4개 카드와 링크 대상(추천은 설명만)", async () => {
    const { wrapper } = await mountS01();
    const cards = wrapper.get("[data-testid='s01-features']").findAll("article");
    expect(cards).toHaveLength(4);
    expect(wrapper.get("[data-testid='s01-feature-link-simulator']").attributes("href")).toBe(
      "/campus",
    );
    expect(wrapper.get("[data-testid='s01-feature-link-ai']").attributes("href")).toBe(
      "/campus/terminal/ta",
    );
    expect(wrapper.get("[data-testid='s01-feature-link-community']").attributes("href")).toBe(
      "/lounge",
    );
    expect(wrapper.find("[data-testid='s01-feature-link-recommendation']").exists()).toBe(false);
    expect(wrapper.get("[data-testid='s01-feature-recommendation']").text()).toContain("다음 실험");
  });
});

describe("S01 골든벨 배너", () => {
  it("진행 중 회차가 있으면 배너와 입장 링크를 보여 준다", async () => {
    eventsMock.mockResolvedValueOnce([makeEvent()]);
    const { wrapper } = await mountS01();
    const banner = wrapper.get("[data-testid='golden-bell-banner']");
    expect(banner.text()).toContain("골든벨 진행 중");
    expect(wrapper.get("[data-testid='golden-bell-enter']").attributes("href")).toBe(
      "/golden-bell/5",
    );

    await wrapper.get("[data-testid='golden-bell-banner-close']").trigger("click");
    expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);
  });

  it("골든벨 API가 실패해도 첫 화면은 그대로 뜬다", async () => {
    eventsMock.mockRejectedValueOnce(
      new ApiError({ status: 503, code: "SERVICE_UNAVAILABLE", message: "down" }),
    );
    const { wrapper } = await mountS01();
    expect(eventsMock).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);
    expect(wrapper.get("h1").text()).toBe("CS 실험 캠퍼스");
    expect(wrapper.find("[data-testid='s01-explore']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s01-features']").exists()).toBe(true);
  });

  it("1분마다 다시 확인하고, 화면을 떠나면 멈춘다", async () => {
    vi.useFakeTimers();
    const { wrapper } = await mountS01();
    expect(eventsMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(eventsMock).toHaveBeenCalledTimes(2);
    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(120_000);
    expect(eventsMock).toHaveBeenCalledTimes(2);
  });
});
