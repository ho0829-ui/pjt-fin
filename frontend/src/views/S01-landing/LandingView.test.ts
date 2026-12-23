import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import type { AuthSession } from "@/api/client";
import { ApiError } from "@/api/errors";
import * as goldenBellApi from "@/api/goldenBell";
import { useAuthStore } from "@/stores/auth";

import * as introGate from "./intro/introGate";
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

const verifiedSession: AuthSession = {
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
};

async function mountS01(authState: "anonymous" | "authenticated" | "restoring" = "anonymous") {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (authState === "authenticated") {
    auth.setSession(verifiedSession);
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

// 닫지 않은 화면의 인트로가 다음 테스트 도중에 열리면 활성 pinia가 바뀐다.
enableAutoUnmount(afterEach);

beforeEach(() => {
  vi.clearAllMocks();
  eventsMock.mockResolvedValue([]);
  vi.spyOn(introGate, "shouldAutoPlayIntro").mockReturnValue(false);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("S01 첫 화면 — 히어로", () => {
  it("서비스 이름·한 줄 소개를 h1과 함께 보여 준다", async () => {
    const { wrapper } = await mountS01();
    expect(wrapper.get("h1").text()).toBe("컴원정");
    expect(wrapper.get("[data-testid='s01-tagline']").text()).toContain("시뮬레이터로 CS를");
    expect(wrapper.findAll("h1")).toHaveLength(1);
    expect(wrapper.findAll("h2").map((h) => h.text())).toEqual(["연구원이 하는 일"]);
    expect(wrapper.get("[data-testid='s01-eyebrow']").text()).toContain(
      "AI 기반 인터랙티브 CS 실험 캠퍼스",
    );
  });

  it("비로그인이면 캠퍼스로 가기와 로그인 두 버튼", async () => {
    const { wrapper } = await mountS01("anonymous");
    expect(wrapper.get("[data-testid='s01-actions']").findAll("a")).toHaveLength(2);
    expect(wrapper.get("[data-testid='s01-go-campus']").attributes("href")).toBe("/campus");
    expect(wrapper.get("[data-testid='s01-login']").attributes("href")).toBe("/login");
  });

  it("로그인 상태면 캠퍼스로 가기 하나만 보인다", async () => {
    const { wrapper } = await mountS01("authenticated");
    const actions = wrapper.get("[data-testid='s01-actions']");
    expect(actions.findAll("a")).toHaveLength(1);
    expect(wrapper.get("[data-testid='s01-go-campus']").text()).toBe("캠퍼스로 가기");
    expect(wrapper.get("[data-testid='s01-go-campus']").attributes("href")).toBe("/campus");
    expect(wrapper.find("[data-testid='s01-login']").exists()).toBe(false);
  });

  it("세션 복구 중에도 캠퍼스 버튼은 바로 보이고, 로그인은 같은 크기의 숨은 자리만 둔다", async () => {
    const { wrapper } = await mountS01("restoring");
    const campus = wrapper.get("[data-testid='s01-go-campus']");
    expect(campus.attributes("href")).toBe("/campus");
    expect(campus.classes()).not.toContain("invisible");
    expect(campus.attributes("aria-hidden")).toBeUndefined();

    expect(wrapper.find("[data-testid='s01-login']").exists()).toBe(false);
    const placeholder = wrapper.get("[data-testid='s01-auth-placeholder']");
    expect(placeholder.attributes("aria-hidden")).toBe("true");
    expect(placeholder.classes()).toContain("invisible");
    expect(wrapper.get("[data-testid='s01-actions']").findAll("a")).toHaveLength(1);
  });

  it.each(["anonymous", "authenticated"] as const)(
    "세션 복구가 끝나도(%s) 캠퍼스 버튼은 같은 요소·같은 문구로 남는다",
    async (result) => {
      const { wrapper } = await mountS01("restoring");
      const before = wrapper.get("[data-testid='s01-go-campus']");
      const elementBefore = before.element;
      expect(before.text()).toBe("캠퍼스로 가기");

      const auth = useAuthStore();
      if (result === "authenticated") auth.setSession(verifiedSession);
      else auth.initialized = true;
      await flushPromises();

      const after = wrapper.get("[data-testid='s01-go-campus']");
      expect(after.element).toBe(elementBefore);
      expect(after.text()).toBe("캠퍼스로 가기");
      expect(wrapper.find("[data-testid='s01-auth-placeholder']").exists()).toBe(false);
      expect(wrapper.find("[data-testid='s01-login']").exists()).toBe(result === "anonymous");
    },
  );
});

describe("S01 인트로", () => {
  const introShown = () => document.querySelector("[data-testid='s01-intro']") !== null;
  const introClosed = () => !introShown();

  beforeEach(() => {
    vi.mocked(introGate.shouldAutoPlayIntro).mockRestore();
    vi.stubGlobal("matchMedia", () => ({ matches: false }) as MediaQueryList);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // jsdom에는 WebGL이 없어 3D를 못 그리는 브라우저와 같다.
  it("처음 열 때 한 번 틀고, 못 틀면 직접 눌렀을 때만 까닭을 알려 준다", async () => {
    const { wrapper } = await mountS01();
    const problem = () => wrapper.find("[data-testid='s01-intro-problem']");
    await vi.waitUntil(introShown);
    await vi.waitUntil(introClosed, 3000);
    expect(problem().exists()).toBe(false);

    await wrapper.get("[data-testid='s01-intro-replay']").trigger("click");
    await vi.waitUntil(introShown);
    expect(problem().exists()).toBe(false);
    await vi.waitUntil(introClosed, 3000);
    expect(problem().text()).toContain("그래픽 가속");
    wrapper.unmount();

    // 안에서 첫 화면으로 돌아온 경우
    const again = await mountS01();
    expect(introShown()).toBe(false);
    expect(again.wrapper.find("[data-testid='s01-intro-replay']").exists()).toBe(true);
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
    expect(wrapper.get("h1").text()).toBe("컴원정");
    expect(wrapper.find("[data-testid='s01-go-campus']").exists()).toBe(true);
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
