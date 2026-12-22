import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/errors";
import * as myLabApi from "@/api/myLab";
import { useAuthStore } from "@/stores/auth";

import MyLabSummaryView from "./MyLabSummaryView.vue";

vi.mock("@/api/myLab");

const SUMMARY: myLabApi.MyLabSummary = {
  progress: {
    overall: { completed: 6, total: 24, percent: 25 },
    buildings: [
      { slug: "os", name: "운영체제 연구동", completed: 6, total: 6, percent: 100 },
      { slug: "db", name: "데이터베이스 연구동", completed: 0, total: 6, percent: 0 },
    ],
  },
  recent_experiments: [
    {
      slug: "cpu-lab",
      title: "CPU 스케줄링 실험실",
      building_slug: "os",
      status: "completed",
      best_score: 80,
      last_visited_at: "2026-12-20T03:00:00Z",
    },
  ],
  weak_concepts: [
    { slug: "deadlock", name: "교착 상태", wrong_count: 3, last_wrong_at: "2026-12-20T03:00:00Z" },
  ],
  due_reviews_count: 2,
  posts_count: 1,
  following_count: 4,
  followers_count: 5,
};

async function mountView(authenticated = true) {
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  auth.initialized = true;
  if (authenticated) {
    auth.accessToken = "test";
    auth.me = { id: 1, nickname: "연구원" } as typeof auth.me;
  }
  const wrapper = mount(MyLabSummaryView, {
    global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
  });
  await flushPromises();
  return { wrapper, auth };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(myLabApi.getMyLabSummary).mockResolvedValue(SUMMARY);
});

describe("T5 내 연구실 요약", () => {
  it("진행도·최근 실험·약점 개념을 보이고, 약점은 노선도로 이어진다", async () => {
    const { wrapper } = await mountView();
    expect(wrapper.get("[data-testid='t5-overall']").text()).toContain("6 / 24");
    expect(wrapper.get("[data-testid='t5-recent-cpu-lab']").text()).toContain("최고 80점");
    expect(wrapper.get("[data-testid='t5-count-reviews']").text()).toContain("2");
    const weak = wrapper
      .findAllComponents(RouterLinkStub)
      .find((link) => link.attributes("data-testid") === "t5-weak-deadlock");
    expect(weak?.props("to")).toEqual({
      path: "/campus/terminal/metro",
      query: { focus: "deadlock" },
    });
  });

  it("비로그인이면 부르지 않고 로그인으로 안내한다", async () => {
    const { wrapper } = await mountView(false);
    expect(wrapper.find("[data-testid='t5-login']").exists()).toBe(true);
    expect(myLabApi.getMyLabSummary).not.toHaveBeenCalled();
  });

  it("실패하면 다시 시도할 수 있다", async () => {
    vi.mocked(myLabApi.getMyLabSummary).mockRejectedValueOnce(
      new ApiError({ code: "INTERNAL_ERROR", message: "오류", status: 500 }),
    );
    const { wrapper } = await mountView();
    await wrapper.get("[data-testid='t5-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='t5-overall']").exists()).toBe(true);
  });

  it("기록이 없으면 첫 실험으로 안내한다", async () => {
    vi.mocked(myLabApi.getMyLabSummary).mockResolvedValue({
      ...SUMMARY,
      recent_experiments: [],
      weak_concepts: [],
    });
    const { wrapper } = await mountView();
    expect(wrapper.find("[data-testid='t5-recent-empty']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t5-weak-empty']").exists()).toBe(true);
  });

  it("로그아웃하면 이전 사용자의 기록을 지운다", async () => {
    const { wrapper, auth } = await mountView();
    auth.clear();
    await flushPromises();
    expect(wrapper.text()).not.toContain("CPU 스케줄링 실험실");
  });
});
