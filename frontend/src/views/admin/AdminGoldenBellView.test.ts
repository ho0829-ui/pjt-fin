import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  createGbEvent,
  getAdminGbEvent,
  getAdminGbEvents,
  getGbQuestionPool,
  type GbAdminEvent,
  type GbPoolQuestion,
} from "@/api/admin";
import { apiError } from "@/views/S22-lounge/loungeTestUtils";

import AdminGoldenBellView from "./AdminGoldenBellView.vue";
import { mountAdmin } from "./adminTestUtils";

vi.mock("@/api/admin", async (original) => ({
  ...(await original<typeof import("@/api/admin")>()),
  createGbEvent: vi.fn(),
  getAdminGbEvent: vi.fn(),
  getAdminGbEvents: vi.fn(),
  getGbQuestionPool: vi.fn(),
}));

const question = (id: number): GbPoolQuestion => ({
  question_id: id,
  experiment_slug: "cpu-scheduling",
  experiment_title: "CPU 스케줄링",
  building_slug: "os",
  kind: "choice",
  body: `문제 ${id}`,
  choices: ["가", "나"],
  answer: 1,
  explanation: "설명",
});

const event: GbAdminEvent = {
  id: 8,
  title: "연말 골든벨",
  scheduled_at: "2030-12-24T05:00:00Z",
  status: "scheduled",
  question_count: 1,
  time_limit_sec: 20,
  participant_count: 0,
  join_url: "http://localhost/golden-bell/8",
  questions: [{ ...question(3), seq: 1 }],
  live: {
    event_id: 8,
    status: "scheduled",
    phase: null,
    seq: 0,
    question_count: 1,
    deadline_at: null,
    answer_grace_ms: 500,
    alive: 0,
    participant_count: 0,
  },
};

const createMock = vi.mocked(createGbEvent);

beforeEach(() => {
  createMock.mockReset().mockResolvedValue(event);
  vi.mocked(getAdminGbEvent).mockReset().mockResolvedValue(event);
  vi.mocked(getAdminGbEvents)
    .mockReset()
    .mockResolvedValue({ items: [event], nextCursor: null });
  vi.mocked(getGbQuestionPool)
    .mockReset()
    .mockResolvedValue({ items: [question(1), question(2), question(3)], nextCursor: null });
});
afterEach(() => {
  document.body.innerHTML = "";
});

async function fillForm(wrapper: VueWrapper): Promise<void> {
  await wrapper.get("#a1-title").setValue("연말 골든벨");
  await wrapper.get("#a1-scheduled-at").setValue("2030-12-24T14:00");
  await wrapper.get("[data-testid='a1-pool-3']").trigger("click");
  await wrapper.get("[data-testid='a1-pool-1']").trigger("click");
}

describe("A1 골든벨 회차", () => {
  it("목록의 시각은 한국 시각이고, 상세에서 정답을 표시하되 진행 버튼은 없다", async () => {
    const { wrapper, router } = await mountAdmin(AdminGoldenBellView, "/admin/golden-bell");
    expect(wrapper.get("[data-testid='a1-event-8']").text()).toContain("14:00");
    await router.push("/admin/golden-bell?event=8");
    await flushPromises();
    const answered = wrapper.get("[data-testid='a1-answer']").element.closest("li");
    expect(answered?.textContent).toContain("나");
    expect(wrapper.get("[data-testid='a1-run-note']").text()).toBe("진행 화면은 준비 중이에요.");
    expect(wrapper.get("[data-testid='a1-detail']").findAll("button")).toHaveLength(0);
  });

  it("없는 회차는 찾을 수 없다고 알린다", async () => {
    vi.mocked(getAdminGbEvent).mockRejectedValue(apiError(404, "NOT_FOUND"));
    const { wrapper } = await mountAdmin(AdminGoldenBellView, "/admin/golden-bell?event=999");
    expect(wrapper.find("[data-testid='a1-not-found']").exists()).toBe(true);
  });

  it("적은 시각을 한국 시각으로 읽고, 고른 순서대로 문제를 보낸 뒤 상세로 간다", async () => {
    const { wrapper, router } = await mountAdmin(AdminGoldenBellView, "/admin/golden-bell?new=1");
    await fillForm(wrapper);
    await wrapper.get("form.d-flex").trigger("submit");
    await flushPromises();
    expect(createMock).toHaveBeenCalledWith({
      title: "연말 골든벨",
      scheduled_at: "2030-12-24T05:00:00.000Z",
      time_limit_sec: 15,
      question_ids: [3, 1],
    });
    expect(router.currentRoute.value.query).toEqual({ event: "8" });
  });

  it("빈 칸과 지난 시각은 보내지 않고 칸마다 이유를 보인다", async () => {
    const { wrapper } = await mountAdmin(AdminGoldenBellView, "/admin/golden-bell?new=1");
    await wrapper.get("#a1-scheduled-at").setValue("2020-01-01T10:00");
    await wrapper.get("#a1-time-limit").setValue(3);
    await wrapper.get("form.d-flex").trigger("submit");
    await flushPromises();
    expect(createMock).not.toHaveBeenCalled();
    expect(wrapper.get("#a1-title-error").text()).toContain("제목");
    expect(wrapper.get("#a1-scheduled-at-error").text()).toContain("뒤의 시각");
    expect(wrapper.get("#a1-time-limit-error").text()).toContain("5초에서 60초");
    expect(wrapper.find("[data-testid='a1-questions-error']").exists()).toBe(true);
    expect(document.activeElement?.id).toBe("a1-title");

    await wrapper.get("#a1-title").setValue("연말 골든벨");
    expect(wrapper.find("#a1-title-error").exists()).toBe(false);
    expect(wrapper.find("#a1-time-limit-error").exists()).toBe(true);
  });

  it("서버가 거절한 칸을 표시하고, 연결 실패는 쓰던 내용을 지키며 알린다", async () => {
    const { wrapper } = await mountAdmin(AdminGoldenBellView, "/admin/golden-bell?new=1");
    await fillForm(wrapper);
    createMock.mockRejectedValueOnce(
      apiError(400, "VALIDATION_FAILED", "입력을 확인해 주세요.", {
        details: { question_ids: ["출제할 수 없는 문제가 있어요."] },
      }),
    );
    await wrapper.get("form.d-flex").trigger("submit");
    await flushPromises();
    expect(wrapper.get("[data-testid='a1-questions-error']").text()).toContain("출제할 수 없는");

    createMock.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR"));
    await wrapper.get("form.d-flex").trigger("submit");
    await flushPromises();
    expect(wrapper.get("[data-testid='a1-form-error']").text()).toContain("연결하지 못했어요");
    expect(wrapper.get("[data-testid='a1-picked-count']").text()).toContain("2 /");
  });
});
