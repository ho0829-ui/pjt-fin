import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { runAiCheck, type AiCheck, type AiCheckItem } from "@/api/admin";
import { getAiUsage } from "@/api/assistant";
import { apiError, deferred } from "@/views/S22-lounge/loungeTestUtils";

import AdminAiView from "./AdminAiView.vue";
import { mountAdmin } from "./adminTestUtils";

vi.mock("@/api/admin", async (original) => ({
  ...(await original<typeof import("@/api/admin")>()),
  runAiCheck: vi.fn(),
}));
vi.mock("@/api/assistant", async (original) => ({
  ...(await original<typeof import("@/api/assistant")>()),
  getAiUsage: vi.fn(),
}));

const checkMock = vi.mocked(runAiCheck);

function item(name: AiCheckItem["name"], overrides: Partial<AiCheckItem> = {}): AiCheckItem {
  return { name, ok: true, latency_ms: 120, detail: "서버 설명", skipped: false, ...overrides };
}

function checkResult(overrides: Partial<AiCheck> = {}): AiCheck {
  return {
    ok: true,
    ai_mode: "live",
    checked_at: "2026-12-23T01:00:00Z",
    checks: [
      item("config", { latency_ms: 0 }),
      item("connection"),
      item("chat", { latency_ms: 2340 }),
      item("streaming"),
      item("embedding", { actual_dimensions: 1536 }),
    ],
    ...overrides,
  };
}

beforeEach(() => {
  checkMock.mockReset();
  vi.mocked(getAiUsage).mockReset().mockResolvedValue({
    used_today: 0,
    daily_limit: 30,
    remaining: 30,
    ai_mode: "live",
    budget_exceeded: false,
  });
});
afterEach(() => {
  document.body.innerHTML = "";
});

describe("A4 AI 연결 상태", () => {
  it("들어오기만 해서는 점검하지 않고, 눌렀을 때 한 번만 점검한다", async () => {
    const pending = deferred<AiCheck>();
    checkMock.mockReturnValue(pending.promise);
    const { wrapper } = await mountAdmin(AdminAiView, "/admin/ai");
    expect(wrapper.get("[data-testid='a4-mode']").text()).toBe("실제 AI");
    expect(checkMock).not.toHaveBeenCalled();

    const button = wrapper.get("[data-testid='a4-check']");
    await button.trigger("click");
    await button.trigger("click");
    expect(checkMock).toHaveBeenCalledTimes(1);
    pending.resolve(checkResult());
    await flushPromises();
    expect(wrapper.get("[data-testid='a4-item-chat']").text()).toContain("2.3초");
    expect(wrapper.get("[data-testid='a4-item-embedding']").text()).toContain("1,536차원");
  });

  it("실패 이유 코드를 읽는 말로 바꾸고, 코드가 없으면 서버 설명을 쓴다", async () => {
    checkMock.mockResolvedValue(
      checkResult({
        ok: false,
        checks: [
          item("config", { ok: false, detail: "필수 설정 누락" }),
          item("connection", { ok: false, reason: "auth", detail: "x (reason=auth)" }),
          item("chat", { ok: false, skipped: true, latency_ms: null }),
          item("streaming", { ok: false, reason: "timeout" }),
          item("embedding", {
            ok: false,
            reason: "dimension_mismatch",
            expected_dimensions: 1536,
            actual_dimensions: 768,
          }),
        ],
      }),
    );
    const { wrapper } = await mountAdmin(AdminAiView, "/admin/ai");
    await wrapper.get("[data-testid='a4-check']").trigger("click");
    await flushPromises();
    const text = (name: string) => wrapper.get(`[data-testid='a4-item-${name}']`).text();
    expect(text("config")).toContain("필수 설정 누락");
    expect(text("connection")).toContain("키가 맞는지");
    expect(text("connection")).not.toContain("reason=");
    expect(text("chat")).toContain("건너뜀");
    expect(text("streaming")).toContain("제한 시간");
    expect(text("embedding")).toContain("768");
  });

  it("웹 서버와 AI 서버의 모드가 다르면 알린다", async () => {
    checkMock.mockResolvedValue(checkResult({ ai_mode: "mock" }));
    const { wrapper } = await mountAdmin(AdminAiView, "/admin/ai");
    await wrapper.get("[data-testid='a4-check']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='a4-mismatch']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='a4-mock']").exists()).toBe(true);
  });

  it("목업이면 실제 AI를 부른다고 하지 않는다", async () => {
    const live = await mountAdmin(AdminAiView, "/admin/ai");
    expect(live.wrapper.get("[data-testid='a4-cost']").text()).toContain("실제 AI를 최대 5번");
    live.wrapper.unmount();

    vi.mocked(getAiUsage).mockResolvedValue({
      used_today: 0,
      daily_limit: 30,
      remaining: 30,
      ai_mode: "mock",
      budget_exceeded: false,
    });
    checkMock.mockResolvedValue(checkResult({ ai_mode: "live" }));
    const { wrapper } = await mountAdmin(AdminAiView, "/admin/ai");
    expect(wrapper.get("[data-testid='a4-cost']").text()).toContain("가짜 응답");
    expect(wrapper.get("[data-testid='a4-cost']").text()).not.toContain("실제 AI");

    // 웹 서버만 목업이고 AI 서버는 실제 AI였다면 다시 알린다.
    await wrapper.get("[data-testid='a4-check']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='a4-cost']").text()).toContain("실제 AI를 최대 5번");
  });

  it("503이면 이유와 다시 시도를 보이고 화면은 그대로 쓴다", async () => {
    checkMock.mockRejectedValueOnce(apiError(503, "AI_UNAVAILABLE", "AI 서버가 꺼져 있어요."));
    const { wrapper } = await mountAdmin(AdminAiView, "/admin/ai");
    await wrapper.get("[data-testid='a4-check']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='a4-error']").text()).toContain("연결하지 못했어요");
    checkMock.mockResolvedValue(checkResult());
    await wrapper.get("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='a4-item-config']").exists()).toBe(true);
  });
});
