import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  getContentSyncStatus,
  runAiCheck,
  startContentSync,
  type ContentSyncStatus,
} from "@/api/admin";
import { getAiUsage } from "@/api/assistant";
import { apiError } from "@/views/S22-lounge/loungeTestUtils";

import AdminContentView from "./AdminContentView.vue";
import { mountAdmin } from "./adminTestUtils";
import { POLL_INTERVAL_MS, POLL_LIMIT_MS } from "./contentSync";

vi.mock("@/api/admin", async (original) => ({
  ...(await original<typeof import("@/api/admin")>()),
  getContentSyncStatus: vi.fn(),
  startContentSync: vi.fn(),
  runAiCheck: vi.fn(),
}));
vi.mock("@/api/assistant", async (original) => ({
  ...(await original<typeof import("@/api/assistant")>()),
  getAiUsage: vi.fn(),
}));

const statusMock = vi.mocked(getContentSyncStatus);
const startMock = vi.mocked(startContentSync);
const usageMock = vi.mocked(getAiUsage);

function status(overrides: Partial<ContentSyncStatus> = {}): ContentSyncStatus {
  return { pending: 0, last_result: null, recent_failures: [], ...overrides };
}

function result(messageId: string, resultStatus = "ok") {
  return {
    message_id: messageId,
    status: resultStatus,
    finished_at: "2026-12-23T01:00:00Z",
    only: null,
    force: false,
    requested_by: "user:1",
    total_changes: 3,
    warnings: 0,
    errors: 0,
  };
}

function useMode(mode: "mock" | "live"): void {
  usageMock.mockResolvedValue({
    used_today: 0,
    daily_limit: 30,
    remaining: 30,
    ai_mode: mode,
    budget_exceeded: false,
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  statusMock.mockReset().mockResolvedValue(status());
  startMock.mockReset().mockResolvedValue({
    message_id: "mine",
    requested_at: "2026-12-23T01:00:00Z",
    only: null,
    force: false,
  });
  usageMock.mockReset();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.innerHTML = "";
});

async function openDialog() {
  const mounted = await mountAdmin(AdminContentView, "/admin/content");
  await mounted.wrapper.get("[data-testid='a3-sync']").trigger("click");
  await flushPromises();
  return mounted;
}

const confirmButton = "[data-testid='admin-dialog-confirm']";

describe("A3 콘텐츠 동기화", () => {
  it("목업이면 검색 자료가 지워진다고 경고하고, 확인에 표시해야 시작한다", async () => {
    useMode("mock");
    const { wrapper } = await openDialog();
    expect(wrapper.get("[data-testid='a3-mock-warning']").text()).toContain("지워져요");
    expect(wrapper.get(confirmButton).attributes("disabled")).toBeDefined();
    await wrapper.get("dialog form").trigger("submit");
    expect(startMock).not.toHaveBeenCalled();

    await wrapper.get("[data-testid='a3-understood']").setValue(true);
    await wrapper.get("dialog form").trigger("submit");
    await flushPromises();
    expect(startMock).toHaveBeenCalledTimes(1);
    // 모드는 가벼운 API로만 읽는다.
    expect(runAiCheck).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("모드를 읽지 못하면 시작할 수 없다", async () => {
    usageMock.mockRejectedValue(apiError(0, "NETWORK_ERROR"));
    const { wrapper } = await openDialog();
    expect(wrapper.find("[data-testid='a3-mode-error']").exists()).toBe(true);
    expect(wrapper.get(confirmButton).attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });

  it("시작한 뒤 끝날 때까지 상태를 다시 읽고 결과를 알린다", async () => {
    useMode("live");
    const { wrapper } = await openDialog();
    statusMock.mockResolvedValue(status({ pending: 1 }));
    await wrapper.get("dialog form").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-testid='a3-watching']").exists()).toBe(true);
    expect(wrapper.get("[data-testid='a3-sync']").attributes("disabled")).toBeDefined();

    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(wrapper.find("[data-testid='a3-watching']").exists()).toBe(true);
    statusMock.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR"));
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(wrapper.get("[data-testid='a3-watching']").text()).toContain("다시 시도");

    statusMock.mockResolvedValue(status({ last_result: result("mine") }));
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(wrapper.get("[data-testid='a3-message']").text()).toContain("3개를 반영했어요");
    const calls = statusMock.mock.calls.length;
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    expect(statusMock).toHaveBeenCalledTimes(calls);
    wrapper.unmount();
  });

  it("글은 저장했지만 검색 자료를 못 만든 실패를 성공으로 알리지 않는다", async () => {
    useMode("live");
    const { wrapper } = await openDialog();
    statusMock.mockResolvedValue(
      status({
        last_result: result("mine"),
        recent_failures: [
          {
            message_id: "mine",
            reason: "internal text",
            failed_at: "2026-12-23T01:00:00Z",
            only: null,
            requested_by: "user:1",
          },
        ],
      }),
    );
    await wrapper.get("dialog form").trigger("submit");
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(wrapper.get("[data-testid='a3-message']").text()).toContain(
      "검색 자료를 만들지 못했어요",
    );
    expect(wrapper.text()).not.toContain("internal text");
    wrapper.unmount();
  });

  it("작업이 오래 끝나지 않으면 멈추고 알리며, 화면을 떠나면 더 읽지 않는다", async () => {
    statusMock.mockResolvedValue(status({ pending: 1 }));
    const { wrapper } = await mountAdmin(AdminContentView, "/admin/content");
    await vi.advanceTimersByTimeAsync(POLL_LIMIT_MS + POLL_INTERVAL_MS);
    expect(wrapper.get("[data-testid='a3-stalled']").text()).toContain("Celery");
    await wrapper.get("[data-testid='a3-stalled'] button").trigger("click");
    wrapper.unmount();
    const calls = statusMock.mock.calls.length;
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    expect(statusMock).toHaveBeenCalledTimes(calls);
  });
});
