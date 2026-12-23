import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as advisorApi from "@/api/advisor";
import { ApiError } from "@/api/errors";
import * as experimentsApi from "@/api/experiments";
import { useAuthStore } from "@/stores/auth";
import { useExperimentHandoffStore } from "@/stores/experimentHandoff";

import AssignmentsView from "./AssignmentsView.vue";

vi.mock("@/api/advisor", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/advisor")>()),
  listAdvisorAssignments: vi.fn(),
  getTodayReviews: vi.fn(),
}));
vi.mock("@/api/experiments", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/experiments")>()),
  getExperimentProgress: vi.fn(),
}));

const listMock = vi.mocked(advisorApi.listAdvisorAssignments);
const progressMock = vi.mocked(experimentsApi.getExperimentProgress);

const SLUG = "tcp-connection-and-congestion";
const NOW = Date.parse("2026-12-23T05:00:00Z");
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString();

const card = (id: number, createdAt = ago(0), slug = SLUG) =>
  ({
    id,
    experiment_id: 1,
    experiment_slug: slug,
    experiment_title: "TCP 연결 제어와 혼잡 제어",
    building_slug: "network",
    type_key: "panel",
    kind: "misconception_lab",
    misconception: "오개념",
    reason: "안내",
    status: "assigned",
    due_at: "2026-12-26T14:59:00Z",
    created_at: createdAt,
    updated_at: createdAt,
  }) as advisorApi.AdvisorAssignmentItem;
const page = (...assignments: advisorApi.AdvisorAssignmentItem[]) => ({
  assignments,
  nextCursor: null,
});

let mounted: VueWrapper | null = null;

function setVisibility(value: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, value });
  document.dispatchEvent(new Event("visibilitychange"));
}

/** `attempts`가 없으면 방금 푼 문제가 없는 것이다. */
async function open(attempts: boolean[] | null, emailVerified = true) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "test-token",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 1,
      email: "t3@example.com",
      nickname: "과제테스터",
      role: "user",
      email_verified: emailVerified,
      auth_provider: "local",
      created_at: "2026-12-19T00:00:00Z",
    },
  });
  if (attempts) {
    useExperimentHandoffStore().setResult({
      experimentSlug: SLUG,
      attempts: attempts.map((is_correct, i) => ({
        questionId: i + 1,
        is_correct,
        answer: "A",
        explanation: "",
        misconception: null,
      })),
      metrics: null,
    });
  }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/assignments", component: AssignmentsView },
      { path: "/:rest(.*)*", component: { template: "<div />" } },
    ],
  });
  await router.push("/campus/terminal/assignments");
  const show = async () => {
    mounted = mount(AssignmentsView, { global: { plugins: [pinia, router] } });
    await flushPromises();
    return mounted;
  };
  return { wrapper: await show(), router, show };
}

async function pass(ms: number) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}
const has = (w: VueWrapper, id: string) => w.find(`[data-testid='${id}']`).exists();

beforeEach(() => {
  vi.clearAllMocks();
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
  setVisibility("visible");
  listMock.mockResolvedValue(page());
  progressMock.mockResolvedValue({
    updated_at: ago(3),
  } as experimentsApi.ExperimentProgress);
  vi.mocked(advisorApi.getTodayReviews).mockResolvedValue({
    service_date: "2026-12-23",
    total: 0,
    reviews: [],
  });
});

afterEach(() => {
  mounted?.unmount();
  mounted = null;
  vi.useRealTimers();
  setVisibility("visible");
});

describe("T3 과제가 만들어지는 동안 저절로 갱신", () => {
  it("방금 틀렸으면 준비 안내를 보여 주고, 과제가 생기면 카드로 바꾸고 멈춘다", async () => {
    const { wrapper } = await open([true, false]);
    expect(wrapper.get("[data-testid='t3-waiting']").text()).toBe(
      "지도교수가 과제를 준비하고 있어요",
    );
    expect(has(wrapper, "t3-empty")).toBe(false);

    await pass(3000);
    expect(listMock).toHaveBeenCalledTimes(2);
    expect(has(wrapper, "t3-waiting")).toBe(true);

    listMock.mockResolvedValue(page(card(9)));
    await pass(3000);
    expect(has(wrapper, "t3-card-9")).toBe(true);
    expect(has(wrapper, "t3-waiting")).toBe(false);
    expect(wrapper.get("[data-testid='t3-announcer']").text()).toBe("새 과제가 도착했어요.");

    await pass(60_000);
    expect(listMock).toHaveBeenCalledTimes(3);
  });

  it("30초가 지나도 안 생기면 평소 화면으로 돌아가고, 다시 열어도 또 기다리지 않는다", async () => {
    const { wrapper, show } = await open([false]);
    await pass(29_000);
    expect(has(wrapper, "t3-waiting")).toBe(true);
    await pass(1000);
    expect(has(wrapper, "t3-waiting")).toBe(false);
    expect(has(wrapper, "t3-empty")).toBe(true);
    const calls = listMock.mock.calls.length;
    expect(calls).toBe(11);
    await pass(60_000);
    expect(listMock).toHaveBeenCalledTimes(calls);

    wrapper.unmount();
    progressMock.mockResolvedValue({
      updated_at: new Date().toISOString(),
    } as experimentsApi.ExperimentProgress);
    const again = await show();
    expect(has(again, "t3-waiting")).toBe(false);
  });

  it.each([
    ["푼 문제가 없으면", null, true],
    ["모두 맞혔으면", [true, true], true],
    ["이메일 인증 전이면", [false], false],
  ])("%s 요청을 늘리지 않는다", async (_name, attempts, verified) => {
    const { wrapper } = await open(attempts as boolean[] | null, verified as boolean);
    await pass(60_000);
    expect(has(wrapper, "t3-waiting")).toBe(false);
    expect(listMock).toHaveBeenCalledTimes(1);
    expect(progressMock).not.toHaveBeenCalled();
  });

  it("푼 지 오래됐거나 그 과제가 이미 와 있으면 기다리지 않는다", async () => {
    progressMock.mockResolvedValueOnce({
      updated_at: ago(300),
    } as experimentsApi.ExperimentProgress);
    const old = await open([false]);
    expect(has(old.wrapper, "t3-waiting")).toBe(false);
    old.wrapper.unmount();

    listMock.mockResolvedValue(page(card(9, ago(4))));
    const ready = await open([false]);
    expect(has(ready.wrapper, "t3-card-9")).toBe(true);
    expect(has(ready.wrapper, "t3-waiting")).toBe(false);
  });

  it("전에 받은 과제가 있어도 새 과제를 기다리고, 온 과제를 맨 위에 더한다", async () => {
    listMock.mockResolvedValue(page(card(3, ago(86_400))));
    const { wrapper } = await open([false]);
    expect(has(wrapper, "t3-waiting")).toBe(true);
    expect(has(wrapper, "t3-card-3")).toBe(true);

    listMock.mockResolvedValue(page(card(9), card(3, ago(86_400))));
    await pass(3000);
    const cards = wrapper.findAll("[data-testid^='t3-card-']").map((el) => el.attributes());
    expect(cards.map((attrs) => attrs["data-testid"])).toEqual(["t3-card-9", "t3-card-3"]);
  });

  it("화면이 숨으면 멈추고, 돌아오면 바로 한 번 읽는다", async () => {
    const { wrapper } = await open([false]);
    setVisibility("hidden");
    await pass(120_000);
    expect(listMock).toHaveBeenCalledTimes(1);

    listMock.mockResolvedValue(page(card(9)));
    setVisibility("visible");
    await flushPromises();
    expect(listMock).toHaveBeenCalledTimes(2);
    expect(has(wrapper, "t3-card-9")).toBe(true);
  });

  it("탭을 바꾸거나 화면을 떠나면 멈춘다", async () => {
    const { wrapper, router } = await open([false]);
    await wrapper.get("[data-testid='t3-tab-done']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.status).toBe("done");
    expect(has(wrapper, "t3-waiting")).toBe(false);
    await pass(30_000);
    expect(listMock).toHaveBeenCalledTimes(2);

    await wrapper.get("[data-testid='t3-tab-assigned']").trigger("click");
    await flushPromises();
    expect(has(wrapper, "t3-waiting")).toBe(true);
    wrapper.unmount();
    await pass(30_000);
    expect(listMock).toHaveBeenCalledTimes(3);
  });

  it("중간에 한 번 실패해도 계속 읽는다", async () => {
    const { wrapper } = await open([false]);
    listMock.mockRejectedValueOnce(
      new ApiError({ status: 503, code: "SERVICE_UNAVAILABLE", message: "잠시 후" }),
    );
    await pass(3000);
    expect(has(wrapper, "t3-waiting")).toBe(true);
    expect(has(wrapper, "t3-error")).toBe(false);
    listMock.mockResolvedValue(page(card(9)));
    await pass(3000);
    expect(has(wrapper, "t3-card-9")).toBe(true);
  });
});
