import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import * as myLabApi from "@/api/myLab";
import { useAuthStore } from "@/stores/auth";

import MyLabView from "./MyLabView.vue";
import { canEditSubmission, parseTab } from "./tabs";

vi.mock("@/api/myLab", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/myLab")>();
  return {
    ...actual,
    getMyLabSummary: vi.fn(),
    getMyAttemptsPage: vi.fn(),
    getMyPostsPage: vi.fn(),
    getMySubmissionsPage: vi.fn(),
    getMyFollowPage: vi.fn(),
  };
});

const api = vi.mocked(myLabApi);

function makeSummary(overrides: Partial<myLabApi.MyLabSummary> = {}): myLabApi.MyLabSummary {
  return {
    progress: {
      overall: { completed: 5, total: 20, percent: 25 },
      buildings: [
        { slug: "os", name: "운영체제", completed: 3, total: 5, percent: 60 },
        { slug: "network", name: "네트워크", completed: 2, total: 5, percent: 40 },
        { slug: "db", name: "데이터베이스", completed: 0, total: 5, percent: 0 },
        { slug: "ds", name: "자료구조", completed: 0, total: 5, percent: 0 },
      ],
    },
    recent_experiments: [
      {
        slug: "cpu-scheduling",
        title: "CPU 스케줄링",
        building_slug: "os",
        status: "in_progress",
        best_score: 80,
        last_visited_at: "2026-12-21T03:00:00Z",
      },
    ],
    weak_concepts: [
      {
        slug: "deadlock",
        name: "교착 상태",
        wrong_count: 3,
        last_wrong_at: "2026-12-21T03:00:00Z",
      },
    ],
    due_reviews_count: 4,
    posts_count: 2,
    following_count: 7,
    followers_count: 1,
    ...overrides,
  };
}

function makeAttempt(id: number, isCorrect = true): myLabApi.MyAttemptItem {
  return {
    id,
    question_id: id,
    question_key: `q${id}`,
    question_body: `문제 ${id}`,
    experiment_slug: "cpu-scheduling",
    experiment_title: "CPU 스케줄링",
    building_slug: "os",
    context: "experiment",
    answer: "A",
    is_correct: isCorrect,
    hint_level: 0,
    elapsed_ms: 1000,
    created_at: "2026-12-21T03:00:00Z",
  };
}

function makeSubmission(
  id: number,
  status: myLabApi.SubmissionStatus,
  reviewNote = "",
): myLabApi.MySubmissionItem {
  return {
    id,
    title: `제출 ${id}`,
    abstract: "요약",
    type_key: "cpu_scheduler",
    status,
    review_note: reviewNote,
    post_id: null,
    like_count: 0,
    created_at: "2026-12-20T00:00:00Z",
    updated_at: "2026-12-20T00:00:00Z",
  };
}

const empty = { items: [], nextCursor: null };

async function mountS20(path = "/my-lab", options: { authenticated?: boolean } = {}) {
  const { authenticated = true } = options;
  const pinia = createPinia();
  setActivePinia(pinia);
  const authStore = useAuthStore();
  if (authenticated) {
    authStore.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "s20@example.com",
        nickname: "연구실테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-20T00:00:00Z",
      },
    });
  } else {
    const prevAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async () => {
      throw new ApiError({ status: 401, code: "AUTH_REQUIRED", message: "없음" });
    };
    try {
      await authStore.restoreSession();
    } finally {
      apiClient.defaults.adapter = prevAdapter;
    }
  }
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/my-lab", name: "S20", component: MyLabView },
      { path: "/login", name: "S02", component: stub },
      { path: "/campus", name: "S10", component: stub },
      { path: "/campus/terminal/home", name: "T1", component: stub },
      { path: "/campus/terminal/metro", name: "T4", component: stub },
      { path: "/experiments/:slug", name: "S13", component: stub },
      { path: "/lounge", name: "S22", component: stub },
      { path: "/lounge/write", name: "S27-write", component: stub },
      { path: "/lounge/posts/:id", name: "S26", component: stub },
      { path: "/conference/submit", name: "S29", component: stub },
      { path: "/conference/:id", name: "S28", component: stub },
      { path: "/researchers/:nickname", name: "S30", component: stub },
    ],
  });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(MyLabView, {
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}

describe("S20 tabs helpers", () => {
  it("알 수 없는 탭은 기본 진행도로 돌린다", () => {
    expect(parseTab({ tab: "attempts" })).toBe("attempts");
    expect(parseTab({ tab: "weird" })).toBe("progress");
    expect(parseTab({})).toBe("progress");
  });

  it("채택된 제출물만 수정할 수 없다", () => {
    expect(canEditSubmission("accepted")).toBe(false);
    expect(canEditSubmission("rejected")).toBe(true);
    expect(canEditSubmission("reviewing")).toBe(true);
    expect(canEditSubmission("draft")).toBe(true);
  });
});

describe("S20 MyLabView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getMyLabSummary.mockResolvedValue(makeSummary());
    api.getMyAttemptsPage.mockResolvedValue(empty);
    api.getMyPostsPage.mockResolvedValue(empty);
    api.getMySubmissionsPage.mockResolvedValue(empty);
    api.getMyFollowPage.mockResolvedValue(empty);
  });

  it("비로그인이면 로그인 안내만 보이고 API를 부르지 않는다", async () => {
    const { wrapper } = await mountS20("/my-lab", { authenticated: false });
    expect(wrapper.find('[data-testid="s20-anonymous"]').exists()).toBe(true);
    const login = wrapper.get('[data-testid="s20-login"]');
    expect(login.attributes("href")).toBe("/login?redirect=/my-lab");
    expect(api.getMyLabSummary).not.toHaveBeenCalled();
    expect(api.getMyAttemptsPage).not.toHaveBeenCalled();
    expect(api.getMyPostsPage).not.toHaveBeenCalled();
    expect(api.getMySubmissionsPage).not.toHaveBeenCalled();
    expect(api.getMyFollowPage).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("요약 값과 연구동 막대를 순서대로 보여 주고, 진행도 탭에 링크를 건다", async () => {
    const { wrapper } = await mountS20();
    expect(wrapper.get('[data-testid="s20-overall"]').text()).toContain("5 / 20");
    expect(wrapper.find("svg[aria-label='전체 진척도 25%']").exists()).toBe(true);
    const bars = wrapper.findAll('[data-testid^="s20-bar-"]');
    expect(bars.map((b) => b.attributes("data-testid"))).toEqual([
      "s20-bar-os",
      "s20-bar-network",
      "s20-bar-db",
      "s20-bar-ds",
    ]);
    expect(bars[0].text()).toContain("3/5 · 60%");
    expect(wrapper.get('[data-testid="s20-due-reviews"]').text()).toBe("4개");
    expect(wrapper.get('[data-testid="s20-due-reviews"]').attributes("href")).toBe(
      "/campus/terminal/home",
    );
    expect(wrapper.get('[data-testid="s20-posts-count"]').text()).toBe("2");
    expect(wrapper.get('[data-testid="s20-following-count"]').text()).toBe("7");
    expect(wrapper.get('[data-testid="s20-followers-count"]').text()).toBe("1");

    expect(wrapper.get('[data-testid="s20-recent-cpu-scheduling"]').attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );
    expect(wrapper.get('[data-testid="s20-weak-deadlock"]').attributes("href")).toBe(
      "/campus/terminal/metro?focus=deadlock",
    );
    wrapper.unmount();
  });

  it("탭 전환이 URL 쿼리와 맞물리고, 쿼리로 들어오면 그 탭을 연다", async () => {
    const { wrapper, router } = await mountS20();
    expect(wrapper.get('[data-testid="s20-tab-progress"]').attributes("aria-selected")).toBe(
      "true",
    );

    await wrapper.get('[data-testid="s20-tab-submissions"]').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("submissions");
    expect(wrapper.find('[data-testid="s20-submissions"]').exists()).toBe(true);

    await wrapper.get('[data-testid="s20-tab-progress"]').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBeUndefined();
    wrapper.unmount();

    const reopened = await mountS20("/my-lab?tab=follow");
    expect(reopened.wrapper.get('[data-testid="s20-tab-follow"]').attributes("aria-selected")).toBe(
      "true",
    );
    expect(api.getMyFollowPage).toHaveBeenCalledWith("following", { cursor: null });
    reopened.wrapper.unmount();
  });

  it("탭에서 화살표 키로 다음·이전 탭으로 옮기고 포커스를 따라간다", async () => {
    const { wrapper, router } = await mountS20();
    await wrapper.get('[data-testid="s20-tab-progress"]').trigger("keydown", { key: "ArrowRight" });
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("attempts");
    expect(document.activeElement?.getAttribute("data-testid")).toBe("s20-tab-attempts");

    await wrapper.get('[data-testid="s20-tab-attempts"]').trigger("keydown", { key: "ArrowLeft" });
    await wrapper.get('[data-testid="s20-tab-progress"]').trigger("keydown", { key: "ArrowLeft" });
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("follow");
    wrapper.unmount();
  });

  it("풀이 기록은 커서로 더 불러오고, 맞음/틀림 필터를 API 쿼리로 보낸다", async () => {
    api.getMyAttemptsPage
      .mockResolvedValueOnce({ items: [makeAttempt(1), makeAttempt(2, false)], nextCursor: "c2" })
      .mockResolvedValueOnce({ items: [makeAttempt(2, false), makeAttempt(3)], nextCursor: null })
      .mockResolvedValueOnce({ items: [makeAttempt(2, false)], nextCursor: null });
    const { wrapper } = await mountS20("/my-lab?tab=attempts");
    expect(api.getMyAttemptsPage).toHaveBeenLastCalledWith({ cursor: null, isCorrect: null });
    expect(wrapper.find('[data-testid="s20-attempt-1"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="s20-attempt-2"]').exists()).toBe(true);

    await wrapper.get('[data-testid="s20-attempts-more"]').trigger("click");
    await flushPromises();
    expect(api.getMyAttemptsPage).toHaveBeenLastCalledWith({ cursor: "c2", isCorrect: null });
    expect(wrapper.find('[data-testid="s20-attempt-3"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="s20-attempt-2"]')).toHaveLength(1);
    expect(wrapper.find('[data-testid="s20-attempts-more"]').exists()).toBe(false);

    await wrapper.get('[data-testid="s20-attempts-filter-wrong"]').trigger("click");
    await flushPromises();
    expect(api.getMyAttemptsPage).toHaveBeenLastCalledWith({ cursor: null, isCorrect: false });
    expect(wrapper.find('[data-testid="s20-attempt-1"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="s20-attempt-2"]').text()).toContain("틀림");
    wrapper.unmount();
  });

  it("라운지 API가 404면 내 게시글 탭만 '준비 중'이고 다른 탭은 정상이다", async () => {
    api.getMyPostsPage.mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "없음" }),
    );
    api.getMySubmissionsPage.mockResolvedValue({
      items: [makeSubmission(1, "accepted")],
      nextCursor: null,
    });
    const { wrapper } = await mountS20("/my-lab?tab=posts");
    expect(wrapper.find('[data-testid="s20-posts-not-ready"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="error-state"]').exists()).toBe(false);

    await wrapper.get('[data-testid="s20-tab-submissions"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="s20-submission-1"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it("제출물 상태별 배지·반려 사유와 수정 버튼 규칙을 지킨다", async () => {
    api.getMySubmissionsPage.mockResolvedValue({
      items: [
        makeSubmission(1, "reviewing"),
        makeSubmission(2, "accepted"),
        makeSubmission(3, "rejected", "설정 설명이 부족해요"),
      ],
      nextCursor: null,
    });
    const { wrapper } = await mountS20("/my-lab?tab=submissions");
    expect(wrapper.get('[data-testid="s20-submission-status-1"]').text()).toBe("검토 중");
    expect(wrapper.get('[data-testid="s20-submission-status-2"]').text()).toBe("채택");
    expect(wrapper.get('[data-testid="s20-submission-status-3"]').text()).toBe("반려");
    expect(wrapper.get('[data-testid="s20-submission-note-3"]').text()).toContain(
      "설정 설명이 부족해요",
    );
    expect(wrapper.find('[data-testid="s20-submission-note-1"]').exists()).toBe(false);

    expect(wrapper.get('[data-testid="s20-submission-edit-1"]').attributes("href")).toBe(
      "/conference/submit?edit=1",
    );
    expect(wrapper.find('[data-testid="s20-submission-edit-2"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="s20-submission-edit-3"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it("탭마다 빈 상태와 다음 행동 버튼을 따로 보여 준다", async () => {
    api.getMyLabSummary.mockResolvedValue(
      makeSummary({ recent_experiments: [], weak_concepts: [] }),
    );
    const { wrapper } = await mountS20();
    expect(wrapper.get('[data-testid="s20-go-experiment"]').attributes("href")).toBe("/campus");

    const cases: [string, string, string][] = [
      ["attempts", "s20-attempts-go", "/campus"],
      ["posts", "s20-posts-write", "/lounge/write"],
      ["submissions", "s20-submissions-submit", "/conference/submit"],
      ["follow", "s20-follow-find", "/lounge"],
    ];
    for (const [tab, testid, href] of cases) {
      await wrapper.get(`[data-testid="s20-tab-${tab}"]`).trigger("click");
      await flushPromises();
      expect(wrapper.get(`[data-testid="${testid}"]`).attributes("href")).toBe(href);
    }
    wrapper.unmount();
  });

  it("한 탭의 에러는 그 탭에서만 재시도하고 요약·다른 탭을 막지 않는다", async () => {
    api.getMyAttemptsPage
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }))
      .mockResolvedValueOnce({ items: [makeAttempt(9)], nextCursor: null });
    api.getMyFollowPage.mockResolvedValue({
      items: [{ nickname: "커널탐험가", followed_at: "2026-12-20T00:00:00Z" }],
      nextCursor: null,
    });
    const { wrapper } = await mountS20("/my-lab?tab=attempts");
    expect(wrapper.find('[data-testid="s20-summary"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="s20-attempts"] [data-testid="error-state"]').exists()).toBe(
      true,
    );

    await wrapper.get('[data-testid="s20-tab-follow"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="s20-researcher-커널탐험가"]').attributes("href")).toBe(
      `/researchers/${encodeURIComponent("커널탐험가")}`,
    );

    await wrapper.get('[data-testid="s20-tab-attempts"]').trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="s20-attempts"] [data-testid="error-retry"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="s20-attempt-9"]').exists()).toBe(true);
    expect(api.getMyLabSummary).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("요약을 못 불러오면 요약 패널에서 재시도하고 다른 탭은 그대로 쓸 수 있다", async () => {
    api.getMyLabSummary
      .mockRejectedValueOnce(
        new ApiError({ status: 503, code: "SERVICE_UNAVAILABLE", message: "x" }),
      )
      .mockResolvedValueOnce(makeSummary());
    api.getMySubmissionsPage.mockResolvedValue({
      items: [makeSubmission(5, "reviewing")],
      nextCursor: null,
    });
    const { wrapper } = await mountS20("/my-lab?tab=submissions");
    expect(wrapper.find('[data-testid="s20-summary-error"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="s20-submission-5"]').exists()).toBe(true);

    await wrapper
      .get('[data-testid="s20-summary-error"] [data-testid="error-retry"]')
      .trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="s20-summary"]').exists()).toBe(true);
    wrapper.unmount();
  });
});
