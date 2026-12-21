import { mount } from "@vue/test-utils";
import { beforeAll, describe, expect, it } from "vitest";
import { createMemoryHistory } from "vue-router";

import { ApiError, type ErrorCode } from "@/api/errors";
import { AiAccessNotice, AiBudgetExceeded, AiModeBadge, aiStateFromCode } from "@/components/ai";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { createCampusRouter } from "@/router";

beforeAll(() => {
  window.scrollTo = () => {};
});

describe("shared state components", () => {
  it("renders LoadingState with status role, aria-live polite, and skeleton variant", () => {
    const spinner = mount(LoadingState);
    expect(spinner.attributes("role")).toBe("status");
    expect(spinner.attributes("aria-live")).toBe("polite");
    expect(spinner.text()).toContain("불러오는 중…");

    const skeleton = mount(LoadingState, {
      props: { label: "목록 불러오는 중…", variant: "skeleton" },
    });
    expect(skeleton.find(".placeholder-glow").exists()).toBe(true);
    expect(skeleton.text()).toContain("목록 불러오는 중…");
  });

  it("renders EmptyState and emits action when button is clicked", async () => {
    const wrapper = mount(EmptyState, {
      props: {
        title: "아직 기록이 없어요",
        description: "첫 실험을 시작해 보세요.",
        actionLabel: "실험 보러 가기",
      },
    });

    expect(wrapper.text()).toContain("아직 기록이 없어요");
    expect(wrapper.text()).toContain("첫 실험을 시작해 보세요.");

    await wrapper.find("button").trigger("click");
    expect(wrapper.emitted("action")).toHaveLength(1);
  });

  it("renders ErrorState code-specific messages, traceId, and retry event", async () => {
    const cases: Array<{ code: ErrorCode; retryAfter?: number; expected: string }> = [
      { code: "NETWORK_ERROR", expected: "네트워크 상태" },
      { code: "INTERNAL_ERROR", expected: "서버에서 오류" },
      { code: "SERVICE_UNAVAILABLE", expected: "일시적으로 혼잡" },
      { code: "RATE_LIMITED", retryAfter: 30, expected: "30초 후 다시 시도" },
      { code: "NOT_FOUND", expected: "찾을 수 없어요" },
      { code: "FORBIDDEN", expected: "권한이 없어요" },
      { code: "AUTH_REQUIRED", expected: "로그인이 필요해요" },
    ];

    for (const item of cases) {
      const error = new ApiError({
        status: item.code === "NETWORK_ERROR" ? 0 : 400,
        code: item.code,
        message: "raw message",
        traceId: "tr_abc123",
        retryAfter: item.retryAfter,
      });

      const wrapper = mount(ErrorState, { props: { error } });
      expect(wrapper.attributes("role")).toBe("alert");
      expect(wrapper.text()).toContain(item.expected);
      expect(wrapper.find("[data-testid='error-trace']").text()).toContain("tr_abc123");

      await wrapper.find("[data-testid='error-retry']").trigger("click");
      expect(wrapper.emitted("retry")).toHaveLength(1);
    }

    const noTraceError = new ApiError({
      status: 500,
      code: "INTERNAL_ERROR",
      message: "오류",
    });
    const noTraceWrapper = mount(ErrorState, { props: { error: noTraceError } });
    expect(noTraceWrapper.find("[data-testid='error-trace']").exists()).toBe(false);

    const canceledError = new ApiError({
      status: 0,
      code: "CANCELED",
      message: "요청이 취소됐어요.",
    });
    const canceledWrapper = mount(ErrorState, { props: { error: canceledError } });
    expect(canceledWrapper.find("[data-testid='error-state']").exists()).toBe(false);
  });
});

describe("shared AI components & aiState mapping", () => {
  it("maps every AI error code in aiStateFromCode()", () => {
    expect(aiStateFromCode("AI_BUDGET_EXCEEDED")).toBe("budget");
    expect(aiStateFromCode("EMAIL_NOT_VERIFIED")).toBe("email");
    expect(aiStateFromCode("GUEST_NOT_ALLOWED")).toBe("guest");
    expect(aiStateFromCode("AUTH_REQUIRED")).toBe("login");
    expect(aiStateFromCode("AI_UNAVAILABLE")).toBe("unavailable");
    expect(aiStateFromCode("RATE_LIMITED")).toBeNull();
    expect(aiStateFromCode("NETWORK_ERROR")).toBeNull();
    expect(aiStateFromCode("CANCELED")).toBeNull();
    expect(aiStateFromCode("constructor")).toBeNull();
    expect(aiStateFromCode("toString")).toBeNull();
    expect(aiStateFromCode(null)).toBeNull();
  });

  it("renders AiModeBadge only when aiMode is mock", () => {
    const mockBadge = mount(AiModeBadge, { props: { aiMode: "mock" } });
    expect(mockBadge.find("[data-testid='ai-mode-badge']").exists()).toBe(true);
    expect(mockBadge.text()).toContain("목업 모드");

    const liveBadge = mount(AiModeBadge, { props: { aiMode: "live" } });
    expect(liveBadge.find("[data-testid='ai-mode-badge']").exists()).toBe(false);
    expect(liveBadge.text()).toBe("");
  });

  it("renders AiAccessNotice with resend slot and polite aria-live only on changing text", async () => {
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const emailNotice = mount(AiAccessNotice, {
      props: {
        reason: "EMAIL_NOT_VERIFIED",
        statusMessage: "인증 메일을 다시 보냈어요.",
      },
      slots: {
        resend: '<button type="button" data-testid="resend-btn">재발송</button>',
      },
      global: { plugins: [router] },
    });

    expect(emailNotice.attributes("aria-live")).toBeUndefined();
    expect(emailNotice.find("[data-testid='resend-btn']").exists()).toBe(true);
    const liveRegion = emailNotice.find("[data-testid='ai-access-status']");
    expect(liveRegion.attributes("aria-live")).toBe("polite");
    expect(liveRegion.text()).toContain("인증 메일을 다시 보냈어요.");

    const guestNotice = mount(AiAccessNotice, {
      props: { reason: "GUEST_NOT_ALLOWED" },
      global: { plugins: [router] },
    });
    expect(guestNotice.text()).toContain("게스트는 AI 조교를 쓸 수 없어요");
    expect(guestNotice.find("a[href='/login']").exists()).toBe(true);

    const anonNotice = mount(AiAccessNotice, {
      props: { reason: "AUTH_REQUIRED" },
      global: { plugins: [router] },
    });
    expect(anonNotice.text()).toContain("로그인하면 조교에게 물어볼 수 있어요");
    expect(anonNotice.find("a[href='/login']").exists()).toBe(true);
  });

  it("renders AiBudgetExceeded with custom titleAs and fallbackHint", () => {
    const defaultTitle = mount(AiBudgetExceeded);
    expect(defaultTitle.find("p").text()).toContain("오늘 AI 사용 한도에 도달했어요");
    expect(defaultTitle.find("h1").exists()).toBe(false);

    const withH1AndHint = mount(AiBudgetExceeded, {
      props: {
        titleAs: "h1",
        fallbackHint: "준비 큐의 순서를 먼저 확인해 보세요.",
      },
    });
    expect(withH1AndHint.find("h1").text()).toContain("오늘 AI 사용 한도에 도달했어요");
    expect(withH1AndHint.find("[data-testid='ai-fallback-hint']").text()).toContain(
      "준비 큐의 순서를 먼저 확인해 보세요.",
    );
    // 조교 패널(T2·S13)과 같은 사용자 말 "기본 힌트"를 쓴다.
    const hintBox = withH1AndHint.get("[data-testid='ai-fallback-hint']").text();
    expect(hintBox).toContain("대신 기본 힌트를 보여 드려요");
    expect(hintBox).not.toContain("정적");
  });

  it("applies building color token border on Panel when accent is set", () => {
    const wrapper = mount(Panel, {
      props: { accent: "os" },
      slots: { default: "OS 내용" },
    });
    expect(wrapper.classes()).toContain("panel");
    expect(wrapper.attributes("style")).toContain("var(--color-building-os)");
  });
});
