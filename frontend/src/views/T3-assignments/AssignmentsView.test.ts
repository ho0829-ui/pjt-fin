import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as advisorApi from "@/api/advisor";
import { ApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";

import { assignmentStartLink, formatDueLabel } from "./assignmentHelpers";
import AssignmentsView from "./AssignmentsView.vue";

vi.mock("@/api/advisor", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/advisor")>();
  return {
    ...actual,
    listAdvisorAssignments: vi.fn(),
    completeAdvisorAssignment: vi.fn(),
    getTodayReviews: vi.fn(),
  };
});

const listMock = vi.mocked(advisorApi.listAdvisorAssignments);
const completeMock = vi.mocked(advisorApi.completeAdvisorAssignment);
const reviewsMock = vi.mocked(advisorApi.getTodayReviews);

function makeItem(
  overrides: Partial<advisorApi.AdvisorAssignmentItem> = {},
): advisorApi.AdvisorAssignmentItem {
  return {
    id: 7,
    experiment_id: 1,
    experiment_slug: "cpu-scheduling",
    experiment_title: "CPU 스케줄링 실험실",
    building_slug: "os",
    type_key: "cpu_scheduler",
    kind: "misconception_lab",
    misconception: "SJF는 항상 공정하다",
    reason: "긴 작업이 계속 밀리는 상황을 직접 만들어 보세요.",
    status: "assigned",
    due_at: "2026-12-24T14:59:00Z",
    created_at: "2026-12-21T01:00:00Z",
    updated_at: "2026-12-21T01:00:00Z",
    ...overrides,
  };
}

function makeReviews(total = 0): advisorApi.TodayReviewsResponse {
  const reviews = Array.from({ length: Math.min(total, 5) }, (_, i) => ({
    concept_id: i + 1,
    concept_slug: `concept-${i + 1}`,
    concept_name: `개념 ${i + 1}`,
    building_slug: "os",
    next_review_at: "2026-12-21T00:00:00Z",
    interval_days: 1,
    streak: 0,
    overdue: i === 0,
    experiments:
      i === 0 ? [{ slug: "cpu-scheduling", title: "CPU 스케줄링", type_key: "cpu_scheduler" }] : [],
    questions: [],
  }));
  return { service_date: "2026-12-21", total, reviews };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

async function mountT3(
  path = "/campus/terminal/assignments",
  options: { authenticated?: boolean; emailVerified?: boolean; attach?: boolean } = {
    authenticated: true,
  },
) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (options.authenticated) {
    auth.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "t3@example.com",
        nickname: "과제테스터",
        role: "user",
        email_verified: options.emailVerified ?? true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  } else {
    auth.initialized = true;
  }

  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/assignments", name: "T3", component: AssignmentsView },
      { path: "/experiments/:slug", name: "S13", component: stub },
      { path: "/campus", name: "S10", component: stub },
      { path: "/login", name: "S02", component: stub },
      { path: "/auth/verify-email", name: "S04", component: stub },
    ],
  });
  await router.push(path);
  await router.isReady();

  const wrapper = mount(AssignmentsView, {
    global: { plugins: [pinia, router] },
    ...(options.attach ? { attachTo: document.body } : {}),
  });
  await flushPromises();
  return { wrapper, router };
}

beforeEach(() => {
  vi.clearAllMocks();
  listMock.mockResolvedValue({ assignments: [makeItem()], nextCursor: null });
  reviewsMock.mockResolvedValue(makeReviews(0));
});

describe("T3 지도교수 과제함 — 탭과 목록", () => {
  it("기본은 진행 중(assigned) 탭으로 요청하고 탭을 바꾸면 ?status=와 API 쿼리가 바뀐다", async () => {
    const { wrapper, router } = await mountT3();

    expect(listMock).toHaveBeenCalledTimes(1);
    expect(listMock.mock.calls[0]![0]).toMatchObject({ status: "assigned" });
    expect(wrapper.get("[data-testid='t3-tab-assigned']").attributes("aria-selected")).toBe("true");
    expect(wrapper.get("[data-testid='t3-card-7']").text()).toContain("CPU 스케줄링 실험실");
    expect(wrapper.get("[data-testid='t3-misconception-7']").text()).toContain(
      "SJF는 항상 공정하다",
    );
    expect(wrapper.get("[data-testid='t3-reason-7']").text()).toContain("긴 작업이");
    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("진행 중");

    listMock.mockResolvedValueOnce({
      assignments: [makeItem({ id: 8, status: "done" })],
      nextCursor: null,
    });
    await wrapper.get("[data-testid='t3-tab-done']").trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.query.status).toBe("done");
    expect(listMock).toHaveBeenCalledTimes(2);
    expect(listMock.mock.calls[1]![0]).toMatchObject({ status: "done" });
    expect(wrapper.get("[data-testid='t3-tab-done']").attributes("aria-selected")).toBe("true");
    expect(wrapper.find("[data-testid='t3-card-7']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='t3-complete-8']").exists()).toBe(false);

    listMock.mockResolvedValueOnce({ assignments: [], nextCursor: null });
    await wrapper.get("[data-testid='t3-tab-expired']").trigger("click");
    await flushPromises();
    expect(listMock.mock.calls[2]![0]).toMatchObject({ status: "expired" });
  });

  it("?status=expired로 들어오면 만료 탭을 연다. 잘못된 값은 진행 중으로 본다", async () => {
    await mountT3("/campus/terminal/assignments?status=expired");
    expect(listMock.mock.calls[0]![0]).toMatchObject({ status: "expired" });

    listMock.mockClear();
    await mountT3("/campus/terminal/assignments?status=bogus");
    expect(listMock.mock.calls[0]![0]).toMatchObject({ status: "assigned" });
  });

  it("과제 시작 링크는 /experiments/:slug?assignment={id}", async () => {
    const { wrapper } = await mountT3();
    expect(wrapper.get("[data-testid='t3-start-7']").attributes("href")).toBe(
      "/experiments/cpu-scheduling?assignment=7",
    );
    expect(assignmentStartLink({ id: 3, experiment_slug: "a b" })).toEqual({
      path: "/experiments/a%20b",
      query: { assignment: "3" },
    });
  });

  it("커서가 있으면 더 보기로 다음 페이지를 이어 붙인다", async () => {
    listMock.mockResolvedValueOnce({ assignments: [makeItem()], nextCursor: "cur-1" });
    const { wrapper } = await mountT3();

    listMock.mockResolvedValueOnce({
      assignments: [makeItem({ id: 6, experiment_title: "라운드 로빈" })],
      nextCursor: null,
    });
    await wrapper.get("[data-testid='t3-load-more']").trigger("click");
    await flushPromises();

    expect(listMock.mock.calls[1]![0]).toMatchObject({ status: "assigned", cursor: "cur-1" });
    expect(wrapper.find("[data-testid='t3-card-7']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t3-card-6']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t3-load-more']").exists()).toBe(false);
  });
});

describe("T3 완료 처리", () => {
  it("낙관적으로 완료를 보여 주고 중복 클릭은 무시한다", async () => {
    const pending = deferred<advisorApi.AdvisorAssignmentItem>();
    completeMock.mockReturnValueOnce(pending.promise);
    const { wrapper } = await mountT3();

    await wrapper.get("[data-testid='t3-complete-7']").trigger("click");
    await flushPromises();

    expect(completeMock).toHaveBeenCalledWith(7);
    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("완료");
    expect(wrapper.find("[data-testid='t3-complete-7']").exists()).toBe(false);

    // 응답 전 다시 눌러도(버튼이 사라졌고, 남아 있어도) 요청은 1번뿐
    expect(completeMock).toHaveBeenCalledTimes(1);

    pending.resolve(makeItem({ status: "done", updated_at: "2026-12-21T02:00:00Z" }));
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("완료");
  });

  it("만료 과제에서 진행 중 요청이 있으면 버튼이 비활성이라 두 번째 클릭을 보내지 않는다", async () => {
    listMock.mockResolvedValueOnce({
      assignments: [makeItem({ id: 9, status: "expired" })],
      nextCursor: null,
    });
    const pending = deferred<advisorApi.AdvisorAssignmentItem>();
    completeMock.mockReturnValueOnce(pending.promise);
    const { wrapper } = await mountT3("/campus/terminal/assignments?status=expired");

    const button = wrapper.get("[data-testid='t3-complete-9']");
    await button.trigger("click");
    await button.trigger("click");
    await flushPromises();
    expect(completeMock).toHaveBeenCalledTimes(1);

    pending.reject(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }));
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-status-9']").text()).toBe("만료");
  });

  it("실패하면 원래 상태로 되돌리고 오류를 알린다", async () => {
    completeMock.mockRejectedValueOnce(
      new ApiError({ status: 503, code: "SERVICE_UNAVAILABLE", message: "점검 중" }),
    );
    const { wrapper } = await mountT3();

    await wrapper.get("[data-testid='t3-complete-7']").trigger("click");
    await flushPromises();

    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("진행 중");
    expect(wrapper.find("[data-testid='t3-complete-7']").exists()).toBe(true);
    expect(wrapper.get("[data-testid='t3-complete-error-7']").attributes("role")).toBe("alert");

    // 다시 시도해서 성공하면 오류 문구가 사라진다
    completeMock.mockResolvedValueOnce(makeItem({ status: "done" }));
    await wrapper.get("[data-testid='t3-complete-7']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("완료");
    expect(wrapper.find("[data-testid='t3-complete-error-7']").exists()).toBe(false);
  });
});

describe("T3 상태 화면", () => {
  it("빈 목록이면 다음 행동을 알려 준다", async () => {
    listMock.mockResolvedValueOnce({ assignments: [], nextCursor: null });
    const { wrapper } = await mountT3();

    const empty = wrapper.get("[data-testid='t3-empty']");
    expect(empty.text()).toContain("퀴즈를 틀리면 지도교수가");
    expect(wrapper.get("[data-testid='t3-empty-campus']").attributes("href")).toBe("/campus");
  });

  it("목록 API가 실패하면 에러와 다시 시도를 보여 준다", async () => {
    listMock.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "boom", traceId: "tr_abc" }),
    );
    const { wrapper } = await mountT3();

    expect(wrapper.find("[data-testid='t3-error']").exists()).toBe(true);
    listMock.mockResolvedValueOnce({ assignments: [makeItem()], nextCursor: null });
    await wrapper.get("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='t3-card-7']").exists()).toBe(true);
  });

  it("비로그인이면 API를 부르지 않고 로그인 안내를 보여 준다", async () => {
    const { wrapper } = await mountT3("/campus/terminal/assignments", { authenticated: false });

    expect(listMock).not.toHaveBeenCalled();
    expect(reviewsMock).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='t3-login-required']").exists()).toBe(true);
    expect(wrapper.get("[data-testid='t3-login-link']").attributes("href")).toBe(
      "/login?redirect=/campus/terminal/assignments",
    );
  });

  it("이메일 미인증이면 인증 안내를 함께 보여 준다", async () => {
    listMock.mockResolvedValueOnce({ assignments: [], nextCursor: null });
    const { wrapper } = await mountT3("/campus/terminal/assignments", {
      authenticated: true,
      emailVerified: false,
    });

    const notice = wrapper.get("[data-testid='t3-verify-required']");
    expect(notice.text()).toContain("이메일 인증을 하면 지도교수가");
    expect(wrapper.get("[data-testid='t3-verify-link']").attributes("href")).toBe(
      "/auth/verify-email",
    );
    expect(wrapper.find("[data-testid='t3-empty']").exists()).toBe(true);
  });
});

describe("T3 오늘 복습할 개념", () => {
  it("개수와 상위 3개, 관련 실험 링크를 보여 준다", async () => {
    reviewsMock.mockResolvedValueOnce(makeReviews(5));
    const { wrapper } = await mountT3();

    expect(wrapper.get("[data-testid='t3-reviews-total']").text()).toBe("5개");
    const list = wrapper.get("[data-testid='t3-reviews-list']");
    expect(list.findAll("[data-testid^='t3-review-concept-']")).toHaveLength(3);
    expect(list.text()).toContain("외 2개");
    expect(wrapper.get("[data-testid='t3-review-link-concept-1']").attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );
    expect(wrapper.find("[data-testid='t3-review-link-concept-2']").exists()).toBe(false);
  });

  it("복습 API가 실패해도 과제 목록은 보인다", async () => {
    reviewsMock.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "boom" }),
    );
    const { wrapper } = await mountT3();

    expect(wrapper.find("[data-testid='t3-reviews-error']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t3-card-7']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t3-error']").exists()).toBe(false);

    reviewsMock.mockResolvedValueOnce(makeReviews(0));
    await wrapper.get("[data-testid='t3-reviews-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='t3-reviews-empty']").exists()).toBe(true);
  });
});

describe("formatDueLabel", () => {
  const now = Date.parse("2026-12-21T03:00:00Z"); // KST 12/21 12:00

  it("진행 중 과제는 KST 날짜 차이로 남은 일수를 센다", () => {
    expect(formatDueLabel("2026-12-24T14:59:00Z", "assigned", now)?.remaining).toBe("D-3");
    // KST 12/22 00:30 → 다음 날
    expect(formatDueLabel("2026-12-21T15:30:00Z", "assigned", now)?.remaining).toBe("D-1");
    expect(formatDueLabel("2026-12-21T14:00:00Z", "assigned", now)?.remaining).toBe("오늘 마감");
    expect(formatDueLabel("2026-12-21T01:00:00Z", "assigned", now)?.remaining).toBe("기한 지남");
  });

  it("완료·만료 과제와 기한 없는 과제", () => {
    const done = formatDueLabel("2026-12-24T14:59:00Z", "done", now);
    expect(done?.remaining).toBeNull();
    expect(done?.date).toContain("12월 24일");
    expect(formatDueLabel(null, "assigned", now)).toBeNull();
    expect(formatDueLabel("not-a-date", "assigned", now)).toBeNull();
  });
});

describe("T3 검수 후속 — 포커스·안내·접근성", () => {
  it("완료로 표시하면 같은 카드의 '다시 실험하기'로 포커스가 가고 결과를 알린다", async () => {
    const pending = deferred<advisorApi.AdvisorAssignmentItem>();
    completeMock.mockReturnValueOnce(pending.promise);
    const { wrapper } = await mountT3("/campus/terminal/assignments", {
      authenticated: true,
      attach: true,
    });

    const button = wrapper.get<HTMLButtonElement>("[data-testid='t3-complete-7']");
    button.element.focus();
    expect(document.activeElement).toBe(button.element);
    await button.trigger("click");
    await flushPromises();

    const start = wrapper.get("[data-testid='t3-start-7']");
    expect(start.text()).toBe("다시 실험하기");
    expect(document.activeElement).toBe(start.element);
    expect(document.activeElement).not.toBe(document.body);
    // 응답 전에는 아직 알리지 않는다.
    expect(wrapper.get("[data-testid='t3-announcer']").text()).toBe("");

    pending.resolve(makeItem({ status: "done" }));
    await flushPromises();
    const announcer = wrapper.get("[data-testid='t3-announcer']");
    expect(announcer.attributes("role")).toBe("status");
    expect(announcer.text()).toBe("‘CPU 스케줄링 실험실’ 과제를 완료로 표시했어요.");
    wrapper.unmount();
  });

  it("완료가 실패하면 되살아난 '완료로 표시' 버튼으로 포커스를 돌려준다", async () => {
    completeMock.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }),
    );
    const { wrapper } = await mountT3("/campus/terminal/assignments", {
      authenticated: true,
      attach: true,
    });

    const button = wrapper.get<HTMLButtonElement>("[data-testid='t3-complete-7']");
    button.element.focus();
    await button.trigger("click");
    await flushPromises();

    const restored = wrapper.get("[data-testid='t3-complete-7']");
    expect(document.activeElement).toBe(restored.element);
    expect(wrapper.get("[data-testid='t3-announcer']").text()).toBe("");
    expect(wrapper.get("[data-testid='t3-complete-error-7']").attributes("role")).toBe("alert");
    wrapper.unmount();
  });

  it("응답 전에 탭을 바꾸면 실패해도 새 목록의 같은 카드를 되돌리지 않는다", async () => {
    const pending = deferred<advisorApi.AdvisorAssignmentItem>();
    completeMock.mockReturnValueOnce(pending.promise);
    const { wrapper, router } = await mountT3();

    await wrapper.get("[data-testid='t3-complete-7']").trigger("click");
    await flushPromises();

    listMock.mockResolvedValueOnce({
      assignments: [makeItem({ status: "done" })],
      nextCursor: null,
    });
    await router.replace({ query: { status: "done" } });
    await flushPromises();

    pending.reject(new ApiError({ status: 0, code: "NETWORK_ERROR", message: "timeout" }));
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-status-7']").text()).toBe("완료");
    expect(wrapper.find("[data-testid='t3-complete-error-7']").exists()).toBe(false);
  });

  it("카드 버튼 이름에 실험 제목이 들어가고 오개념으로 설명된다", async () => {
    listMock.mockResolvedValueOnce({
      assignments: [
        makeItem({ id: 1, misconception: "오개념 A" }),
        makeItem({ id: 2, misconception: "오개념 B" }),
        makeItem({ id: 3, misconception: null, experiment_title: "URL 여정" }),
      ],
      nextCursor: null,
    });
    const { wrapper } = await mountT3();

    const start1 = wrapper.get("[data-testid='t3-start-1']");
    expect(start1.attributes("aria-label")).toBe("과제 시작 · CPU 스케줄링 실험실");
    expect(start1.attributes("aria-describedby")).toBe("t3-assignment-1-misconception");
    expect(wrapper.get("#t3-assignment-2-misconception").text()).toContain("오개념 B");
    expect(wrapper.get("[data-testid='t3-complete-2']").attributes("aria-label")).toBe(
      "완료로 표시 · CPU 스케줄링 실험실",
    );
    const start3 = wrapper.get("[data-testid='t3-start-3']");
    expect(start3.attributes("aria-label")).toBe("과제 시작 · URL 여정");
    expect(start3.attributes("aria-describedby")).toBeUndefined();
  });

  it("비로그인 로그인 링크는 ?status까지 돌아오도록 현재 경로 전체를 넘긴다", async () => {
    const { wrapper, router } = await mountT3("/campus/terminal/assignments?status=expired", {
      authenticated: false,
    });

    const href = wrapper.get("[data-testid='t3-login-link']").attributes("href")!;
    const resolved = router.resolve(href);
    expect(resolved.path).toBe("/login");
    expect(resolved.query.redirect).toBe("/campus/terminal/assignments?status=expired");
  });

  it("복습 실패 문구는 role=status로 알린다", async () => {
    reviewsMock.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "boom" }),
    );
    const { wrapper } = await mountT3();

    const error = wrapper.get("[data-testid='t3-reviews-error']");
    expect(error.get("[role='status']").text()).toBe("복습 일정을 불러오지 못했어요.");
  });

  it("단말기 대화 상자 안이라 h1을 쓰지 않고 h2 → h3 → h4 순서다", async () => {
    const { wrapper } = await mountT3();

    expect(wrapper.find("h1").exists()).toBe(false);
    expect(wrapper.get("h2").text()).toBe("지도교수 과제함");
    expect(wrapper.findAll("h3").map((h) => h.text())).toEqual(["오늘 복습할 개념", "과제 목록"]);
    expect(wrapper.get("h4").text()).toBe("CPU 스케줄링 실험실");
  });
});

describe("T3 기한 표시 갱신", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("탭을 연 채 자정을 넘기면 1분 안에 D-1이 오늘 마감으로 바뀐다", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    // 기한 12-24 23:59 KST, 지금 12-23 23:59:30 KST → D-1
    vi.setSystemTime(new Date("2026-12-23T14:59:30Z"));
    const { wrapper } = await mountT3();
    expect(wrapper.get("[data-testid='t3-due-7']").text()).toContain("D-1");

    vi.advanceTimersByTime(60_000); // KST 자정을 넘김
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-due-7']").text()).toContain("오늘 마감");
    wrapper.unmount();
  });

  it("숨은 탭에서 돌아오면 바로 다시 계산한다", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    vi.setSystemTime(new Date("2026-12-24T14:58:00Z")); // 기한 1분 전 → 오늘 마감
    const { wrapper } = await mountT3();
    expect(wrapper.get("[data-testid='t3-due-7']").text()).toContain("오늘 마감");

    vi.setSystemTime(new Date("2026-12-24T16:00:00Z")); // 타이머 없이 시간만 흐름(잠자기)
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
    await flushPromises();
    expect(wrapper.get("[data-testid='t3-due-7']").text()).toContain("기한 지남");
    wrapper.unmount();
  });
});
