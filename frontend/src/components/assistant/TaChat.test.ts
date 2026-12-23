import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import * as assistantApi from "@/api/assistant";
import * as clientApi from "@/api/client";
import type { AuthSession } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

import TaChat from "./TaChat.vue";
import {
  controlledSseResponse,
  jsonErrorResponse,
  recordRequest,
  sseEvent,
  sseResponse,
  type ControlledSse,
  type RecordedRequest,
} from "./testing";

vi.mock("@/api/assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/assistant")>();
  return { ...actual, getAiUsage: vi.fn(), getConversation: vi.fn() };
});

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return { ...actual, refreshAuthSession: vi.fn() };
});

const Dummy = defineComponent({ template: "<div />" });

function makeRouter(): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", component: Dummy },
      { path: "/experiments/:slug", component: Dummy },
      { path: "/errors/ai-budget", name: "E02", component: Dummy },
      { path: "/login", component: Dummy },
    ],
  });
}

function session(overrides: Partial<AuthSession["user"]> = {}, token = "tok-1"): AuthSession {
  return {
    access_token: token,
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 1,
      email: "researcher@example.com",
      nickname: "연구원",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
      ...overrides,
    },
  };
}

let usageRemaining = 30;
let requests: RecordedRequest[] = [];
let responder: (req: RecordedRequest, n: number) => Response | Promise<Response>;

function okStream(text = "**RR**은 퀀텀마다 문맥 교환을 해요.", cacheHit = false): Response {
  return sseResponse([
    sseEvent("meta", {
      conversation_id: "11111111-1111-1111-1111-111111111111",
      cache_hit: cacheHit,
    }),
    ...Array.from(text).map((ch) => sseEvent("token", { text: ch })),
    sseEvent("sources", [
      { experiment_slug: "cpu-scheduling", heading: "RR과 문맥 교환" },
      { experiment_slug: "cpu-scheduling", heading: "RR과 문맥 교환" },
    ]),
    sseEvent("done", { tokens_in: 5, tokens_out: 5 }),
  ]);
}

async function mountChat(
  props: Record<string, unknown> = {},
  opts: { login?: boolean; user?: Partial<AuthSession["user"]> } = {},
): Promise<{ wrapper: VueWrapper; router: Router }> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  if (opts.login === false) {
    auth.initialized = true;
  } else {
    auth.setSession(session(opts.user));
  }
  const router = makeRouter();
  await router.push("/");
  await router.isReady();
  const wrapper = mount(TaChat, {
    props: { experimentSlug: "cpu-scheduling", ...props },
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}

async function ask(wrapper: VueWrapper, text: string): Promise<void> {
  await wrapper.find("[data-testid='ta-input']").setValue(text);
  await wrapper.find("[data-testid='ta-form']").trigger("submit");
  await flushPromises();
}

beforeEach(() => {
  usageRemaining = 30;
  requests = [];
  responder = () => okStream();
  vi.mocked(assistantApi.getAiUsage).mockReset();
  vi.mocked(assistantApi.getAiUsage).mockImplementation(async () => ({
    used_today: 30 - usageRemaining,
    daily_limit: 30,
    remaining: usageRemaining,
    ai_mode: "mock",
    budget_exceeded: false,
  }));
  vi.mocked(assistantApi.getConversation).mockReset();
  vi.mocked(clientApi.refreshAuthSession).mockReset();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const req = recordRequest(input, init);
      requests.push(req);
      const res = await responder(req, requests.length);
      if (res.ok) usageRemaining = Math.max(0, usageRemaining - 1);
      return res;
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("TaChat — 정상 스트림", () => {
  it("질문을 보내면 토큰을 이어 붙이고, 끝나면 마크다운·출처·남은 횟수·목업 배지를 보여 준다", async () => {
    const { wrapper } = await mountChat({
      simulatorState: { type: "cpu_scheduler", t: 3, config: { algorithm: "RR", quantum: 2 } },
    });

    expect(wrapper.find("[data-testid='ai-mode-badge']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ta-usage']").text()).toContain("30 / 30");
    expect(wrapper.find("[data-testid='ta-messages']").attributes("aria-live")).toBe("polite");

    await ask(wrapper, "왜 RR이 SJF보다 느려?");

    expect(requests).toHaveLength(1);
    expect(requests[0]!.headers.Authorization).toBe("Bearer tok-1");
    expect(requests[0]!.body).toEqual({
      experiment_slug: "cpu-scheduling",
      conversation_id: null,
      message: "왜 RR이 SJF보다 느려?",
      hint_level: 1,
      simulator_state: { type: "cpu_scheduler", t: 3, config: { algorithm: "RR", quantum: 2 } },
    });

    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.attributes("data-status")).toBe("done");
    expect(answer.find("[data-testid='markdown-view'] strong").text()).toBe("RR");
    expect(answer.find("[data-testid='ta-cache-hit']").exists()).toBe(false);

    const links = answer.findAll("[data-testid='ta-sources'] a");
    expect(links).toHaveLength(1);
    expect(links[0]!.attributes("href")).toBe("/experiments/cpu-scheduling");
    expect(links[0]!.text()).toBe("RR과 문맥 교환");

    expect(wrapper.find("[data-testid='ta-usage']").text()).toContain("29 / 30");
    expect((wrapper.find("[data-testid='ta-input']").element as HTMLTextAreaElement).value).toBe(
      "",
    );
    wrapper.unmount();
  });

  it("스트리밍 중에는 원문을 텍스트로만 보여 주고 보내기 버튼을 막는다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();

    await ask(wrapper, "질문");
    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    sse!.push(sseEvent("token", { text: "<img src=x onerror=alert(1)>" }));
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text']").exists()).toBe(true),
    );

    expect(wrapper.find("[data-testid='ta-streaming-text']").text()).toContain("<img src=x");
    expect(wrapper.find("[data-testid='ta-message-assistant'] img").exists()).toBe(false);
    expect(wrapper.find("[data-testid='ta-send']").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-testid='ta-messages']").attributes("aria-busy")).toBe("true");

    sse!.push(sseEvent("done", { tokens_in: 0, tokens_out: 0 }));
    sse!.close();
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-message-assistant']").attributes("data-status")).toBe(
        "done",
      ),
    );
    expect(wrapper.find("[data-testid='ta-message-assistant'] img").exists()).toBe(false);
    wrapper.unmount();
  });

  it("meta의 conversation_id를 다음 질문에 싣고, 새 대화를 누르면 비운다", async () => {
    const { wrapper } = await mountChat();

    await ask(wrapper, "첫 질문");
    await ask(wrapper, "이어서 질문");
    expect(requests[1]!.body.conversation_id).toBe("11111111-1111-1111-1111-111111111111");

    await wrapper.find("[data-testid='ta-new-conversation']").trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='ta-message-assistant']")).toHaveLength(0);
    expect(wrapper.find("[data-testid='ta-empty']").exists()).toBe(true);

    await ask(wrapper, "새 질문");
    expect(requests[2]!.body.conversation_id).toBeNull();
    wrapper.unmount();
  });

  it("cache_hit이면 작은 표시를 단다", async () => {
    responder = () => okStream("저장된 답", true);
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    expect(wrapper.find("[data-testid='ta-cache-hit']").text()).toBe("저장된 답변");
    wrapper.unmount();
  });

  it("4KB를 넘는 simulator_state는 빼고 보낸다", async () => {
    const big = { type: "cpu_scheduler", t: 0, config: { pad: "x".repeat(5000) } };
    const { wrapper } = await mountChat({ simulatorState: big });
    await ask(wrapper, "질문");
    expect(requests[0]!.body).not.toHaveProperty("simulator_state");
    expect(requests[0]!.body.experiment_slug).toBe("cpu-scheduling");
    wrapper.unmount();
  });
});

describe("TaChat — 오류 상태", () => {
  it("예산 초과(AI_BUDGET_EXCEEDED)면 fallback_hint를 기본 힌트로 보여 주고 E02로 안내한다", async () => {
    responder = () =>
      sseResponse([
        sseEvent("error", { code: "AI_BUDGET_EXCEEDED", fallback_hint: "준비 큐 순서를 보세요." }),
      ]);
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    const budget = wrapper.find("[data-testid='ai-budget-exceeded']");
    expect(budget.exists()).toBe(true);
    expect(budget.find("[data-testid='ai-fallback-hint']").text()).toContain(
      "준비 큐 순서를 보세요.",
    );
    expect(wrapper.find("[data-testid='ta-budget-link']").attributes("href")).toBe(
      "/errors/ai-budget",
    );
    expect(wrapper.find("[data-testid='ta-retry']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("스트림 중 AI_UNAVAILABLE이면 받은 부분과 fallback_hint를 보여 주고 다시 시도할 수 있다", async () => {
    responder = (_req, n) =>
      n === 1
        ? sseResponse([
            sseEvent("meta", { conversation_id: "c-9", cache_hit: false }),
            sseEvent("token", { text: "받은 부분" }),
            sseEvent("error", { code: "AI_UNAVAILABLE", fallback_hint: "기본 힌트 문장" }),
          ])
        : okStream("다시 받은 답");
    const { wrapper } = await mountChat();
    await ask(wrapper, "끊길 질문");

    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.attributes("data-status")).toBe("error");
    expect(answer.find("[data-testid='markdown-view']").text()).toContain("받은 부분");
    // 끊김 안내는 대화 영역(aria-live=polite) 안에서 읽힌다. 안에 role="alert"를 두면 두 번 읽힌다.
    const live = wrapper.find("[data-testid='ta-messages']");
    expect(live.attributes("aria-live")).toBe("polite");
    expect(live.find("[data-testid='ta-unavailable']").text()).toContain(
      "조교 연결이 중간에 끊겼어요",
    );
    expect(live.find("[role='alert']").exists()).toBe(false);
    expect(answer.find("[data-testid='ta-fallback-hint']").text()).toContain("기본 힌트 문장");

    await answer.find("[data-testid='ta-retry']").trigger("click");
    await flushPromises();

    expect(requests).toHaveLength(2);
    expect(requests[1]!.body.message).toBe("끊길 질문");
    expect(requests[1]!.body.conversation_id).toBe("c-9");
    const answers = wrapper.findAll("[data-testid='ta-message-assistant']");
    expect(answers).toHaveLength(1);
    expect(answers[0]!.attributes("data-status")).toBe("done");
    expect(answers[0]!.text()).toContain("다시 받은 답");
    wrapper.unmount();
  });

  it("done 없이 스트림이 끝나면 연결 끊김으로 보여 준다", async () => {
    responder = () =>
      sseResponse([
        sseEvent("meta", { conversation_id: "c", cache_hit: false }),
        sseEvent("token", { text: "반쯤" }),
      ]);
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    expect(wrapper.find("[data-testid='ta-unavailable']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ta-fallback-hint']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("스트림 전 401이면 세션을 갱신하고 다시 보낸다", async () => {
    vi.mocked(clientApi.refreshAuthSession).mockImplementation(async () => {
      const next = session({}, "tok-2");
      useAuthStore().setSession(next);
      return next;
    });
    responder = (_req, n) => (n === 1 ? jsonErrorResponse(401, "AUTH_TOKEN_EXPIRED") : okStream());
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    expect(clientApi.refreshAuthSession).toHaveBeenCalledTimes(1);
    expect(requests.map((r) => r.headers.Authorization)).toEqual(["Bearer tok-1", "Bearer tok-2"]);
    expect(wrapper.find("[data-testid='ta-message-assistant']").attributes("data-status")).toBe(
      "done",
    );
    wrapper.unmount();
  });

  it("게스트 403(GUEST_NOT_ALLOWED)이면 AiAccessNotice 게스트 안내로 바꾼다", async () => {
    responder = () => jsonErrorResponse(403, "GUEST_NOT_ALLOWED", "게스트 불가");
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    expect(wrapper.find("[data-testid='ai-access-notice']").text()).toContain(
      "게스트는 AI 조교를 쓸 수 없어요",
    );
    expect(wrapper.find("[data-testid='ta-form']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("이메일 미인증 403이 오면 이메일 인증 안내로 바꾼다", async () => {
    responder = () => jsonErrorResponse(403, "EMAIL_NOT_VERIFIED", "인증 필요");
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    expect(wrapper.find("[data-testid='ai-access-notice']").text()).toContain(
      "이메일 인증이 필요해요",
    );
    wrapper.unmount();
  });

  it("분당 제한 429면 기다릴 시간을 안내하고 입력을 되살린다", async () => {
    responder = () => jsonErrorResponse(429, "RATE_LIMITED", "too many", { "Retry-After": "20" });
    const { wrapper } = await mountChat();
    await ask(wrapper, "빠른 질문");

    expect(wrapper.find("[data-testid='ta-request-error']").text()).toContain("20초 뒤");
    expect(wrapper.find("[data-testid='ta-request-retry']").exists()).toBe(false);
    expect(wrapper.findAll("[data-testid='ta-message-user']")).toHaveLength(0);
    expect((wrapper.find("[data-testid='ta-input']").element as HTMLTextAreaElement).value).toBe(
      "빠른 질문",
    );
    wrapper.unmount();
  });

  it("스트림 전 503 AI_UNAVAILABLE이면 다시 시도 버튼으로 같은 질문을 보낸다", async () => {
    responder = (_req, n) =>
      n === 1 ? jsonErrorResponse(503, "AI_UNAVAILABLE", "설정 누락") : okStream();
    const { wrapper } = await mountChat();
    await ask(wrapper, "다시 보낼 질문");

    await wrapper.find("[data-testid='ta-request-retry']").trigger("click");
    await flushPromises();
    expect(requests[1]!.body.message).toBe("다시 보낼 질문");
    expect(wrapper.find("[data-testid='ta-request-error']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("멈추기를 누르면 스트림을 끊고 받은 부분을 남긴다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    await ask(wrapper, "긴 질문");
    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    sse!.push(sseEvent("token", { text: "앞부분" }));
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text']").text()).toContain("앞부분"),
    );
    expect(wrapper.find("[data-testid='ta-stop']").exists()).toBe(true);

    await wrapper.find("[data-testid='ta-stop']").trigger("click");
    await flushPromises();

    expect(requests[0]!.signal?.aborted).toBe(true);
    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.attributes("data-status")).toBe("aborted");
    expect(answer.text()).toContain("앞부분");
    expect(answer.find("[data-testid='ta-aborted']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ta-stop']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("화면을 떠나면 진행 중인 스트림을 끊는다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    await vi.waitFor(() => expect(sse).not.toBeNull());
    wrapper.unmount();
    expect(requests[0]!.signal?.aborted).toBe(true);
  });
});

describe("TaChat — 입력·접근 제한", () => {
  it("빈 입력과 2000자 초과는 보내기를 막는다", async () => {
    const { wrapper } = await mountChat();
    const send = () => wrapper.find("[data-testid='ta-send']");

    expect(send().attributes("disabled")).toBeDefined();
    await wrapper.find("[data-testid='ta-input']").setValue("   \n ");
    expect(send().attributes("disabled")).toBeDefined();

    await wrapper.find("[data-testid='ta-input']").setValue("가".repeat(2000));
    expect(send().attributes("disabled")).toBeUndefined();
    expect(wrapper.find("[data-testid='ta-counter']").text()).toContain("2000 / 2000");

    await wrapper.find("[data-testid='ta-input']").setValue("가".repeat(2001));
    expect(send().attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-testid='ta-input']").attributes("aria-invalid")).toBe("true");
    await wrapper.find("[data-testid='ta-form']").trigger("submit");
    await flushPromises();
    expect(requests).toHaveLength(0);
    wrapper.unmount();
  });

  it("Enter로 보내고 Shift+Enter·IME 조합 중 Enter는 보내지 않는다", async () => {
    const { wrapper } = await mountChat();
    const input = wrapper.find("[data-testid='ta-input']");
    await input.setValue("키보드 질문");
    await input.trigger("keydown", { key: "Enter", shiftKey: true });
    await input.trigger("keydown", { key: "Enter", isComposing: true });
    await flushPromises();
    expect(requests).toHaveLength(0);

    await input.trigger("keydown", { key: "Enter" });
    await flushPromises();
    expect(requests).toHaveLength(1);
    wrapper.unmount();
  });

  it("비로그인이면 돌아올 주소를 담은 로그인 안내를 보여 주고 API를 부르지 않는다", async () => {
    const { wrapper, router } = await mountChat({}, { login: false });
    await router.push("/experiments/cpu-scheduling?x=1");
    await flushPromises();

    const notice = wrapper.find("[data-testid='ai-access-notice']");
    expect(notice.text()).toContain("로그인하면 조교에게 물어볼 수 있어요");
    expect(notice.find("a").attributes("href")).toBe(
      `/login?redirect=${encodeURIComponent("/experiments/cpu-scheduling?x=1")}`,
    );
    expect(assistantApi.getAiUsage).not.toHaveBeenCalled();
    expect(requests).toHaveLength(0);
    wrapper.unmount();
  });

  it("이메일 미인증 사용자는 질문 전부터 이메일 인증 안내를 본다", async () => {
    const { wrapper } = await mountChat({}, { user: { email_verified: false } });
    expect(wrapper.find("[data-testid='ai-access-notice']").text()).toContain(
      "이메일 인증이 필요해요",
    );
    expect(wrapper.find("[data-testid='ta-form']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("제한이 없는 사용자(관리자)에게는 남은 횟수 대신 제한 없음을 보여 주고 막지 않는다", async () => {
    vi.mocked(assistantApi.getAiUsage).mockResolvedValue({
      used_today: 35,
      daily_limit: 30,
      remaining: 0,
      unlimited: true,
      ai_mode: "live",
      budget_exceeded: true,
    });
    const { wrapper } = await mountChat();
    expect(wrapper.find("[data-testid='ta-usage']").text()).toBe("질문 수 제한 없음");
    expect(wrapper.find("[data-testid='ta-out-of-questions']").exists()).toBe(false);

    await ask(wrapper, "왜 RR이 SJF보다 느려?");
    expect(requests).toHaveLength(1);
    expect(wrapper.find("[data-testid='ta-message-assistant']").attributes("data-status")).toBe(
      "done",
    );
    wrapper.unmount();
  });

  it("남은 횟수가 0이면 기본 힌트만 나온다고 알려 준다", async () => {
    usageRemaining = 0;
    const { wrapper } = await mountChat();
    expect(wrapper.find("[data-testid='ta-out-of-questions']").exists()).toBe(true);
    wrapper.unmount();
  });
});

describe("TaChat — 힌트 단계", () => {
  it("선택한 단계를 hint_level로 보내고, 3단계는 확인을 거친다", async () => {
    const { wrapper } = await mountChat();

    await wrapper.find("[data-testid='hint-level-2']").trigger("click");
    await ask(wrapper, "개념 힌트 주세요");
    expect(requests[0]!.body.hint_level).toBe(2);

    await wrapper.find("[data-testid='hint-level-3']").trigger("click");
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='hint-level-3']").attributes("aria-pressed")).toBe("false");
    await wrapper.find("[data-testid='hint-level-confirm-yes']").trigger("click");
    expect(wrapper.find("[data-testid='hint-level-3']").attributes("aria-pressed")).toBe("true");

    await ask(wrapper, "정답 알려 주세요");
    expect(requests[1]!.body.hint_level).toBe(3);
    expect(wrapper.findAll("[data-testid='ta-message-user']")[1]!.text()).toContain("3단계");
    wrapper.unmount();
  });
});

describe("TaChat — 검수 반영(#70)", () => {
  it("조교 답의 마크다운 이미지는 렌더링하지 않는다(외부 요청 없음)", async () => {
    responder = () =>
      okStream("앞 ![추적](http://evil.example/p.png) 뒤 [링크](https://example.com)");
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.attributes("data-status")).toBe("done");
    expect(answer.find("[data-testid='markdown-view']").text()).toContain("앞");
    expect(answer.find("img").exists()).toBe(false);
    expect(answer.html()).not.toContain("evil.example");
    expect(answer.find("[data-testid='markdown-view'] a").attributes("href")).toBe(
      "https://example.com",
    );
    wrapper.unmount();
  });

  it("조사가 붙은 굵은 글씨도 **가 남지 않고, 외부 링크는 새 창 속성을 유지한다", async () => {
    responder = () =>
      okStream(
        "**호위 효과(convoy effect)**는 긴 작업 뒤에 짧은 작업이 밀리는 현상이에요. [참고](https://example.com)",
      );
    const { wrapper } = await mountChat();
    await ask(wrapper, "FCFS가 왜 느려?");

    const view = wrapper.find("[data-testid='ta-message-assistant'] [data-testid='markdown-view']");
    expect(view.find("strong").text()).toBe("호위 효과(convoy effect)");
    expect(view.text()).toBe(
      "호위 효과(convoy effect)는 긴 작업 뒤에 짧은 작업이 밀리는 현상이에요. 참고",
    );
    expect(view.find("a").attributes("target")).toBe("_blank");
    expect(view.find("a").attributes("rel")).toBe("noopener noreferrer");
    wrapper.unmount();
  });

  it("스트리밍 중에도 굵은 글씨로 그리고, 이미지·HTML 조각은 요청을 만들지 않으며, 끝나면 라이브 영역에 새로 붙는다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    await ask(wrapper, "FCFS가 왜 느려?");
    const streaming = () => wrapper.find("[data-testid='ta-streaming-text']");

    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    sse!.push(sseEvent("token", { text: "**호위 효과(convoy" }));
    await vi.waitFor(() => expect(streaming().exists()).toBe(true));
    expect(streaming().find("strong").text()).toBe("호위 효과(convoy");
    expect(streaming().text()).not.toContain("*");
    expect(streaming().find(".ta-caret").attributes("aria-hidden")).toBe("true");
    // 토큰마다 새로 그리는 동안 글 전체를 되풀이해 읽지 않게 한다.
    expect(streaming().attributes("aria-live")).toBe("off");

    sse!.push(
      sseEvent("token", {
        text: " effect)**는 ![추적](http://evil.example/p.png) <img src=http://evil.example/q.png> 끝",
      }),
    );
    await vi.waitFor(() => expect(streaming().text()).toContain("끝"));
    expect(streaming().find("strong").text()).toBe("호위 효과(convoy effect)");
    expect(streaming().find("img").exists()).toBe(false);
    expect(streaming().html()).not.toContain("p.png");
    const streamedText = streaming().text();
    const streamedNode = streaming().find("p").element;

    sse!.push(sseEvent("done", { tokens_in: 0, tokens_out: 0 }));
    sse!.close();
    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    await vi.waitFor(() => expect(answer.attributes("data-status")).toBe("done"));
    expect(streaming().exists()).toBe(false);
    expect(answer.find(".ta-caret").exists()).toBe(false);
    const final = answer.find("[data-testid='markdown-view']");
    expect(final.text()).toBe(streamedText);
    expect(final.find("p").element).not.toBe(streamedNode);
    expect(final.element.closest("[aria-live]")!.getAttribute("aria-live")).toBe("polite");
    wrapper.unmount();
  });

  it("굵은 글씨 중간에 멈추면 저장된 원문은 바꾸지 않고 받은 데까지만 남긴다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    sse!.push(sseEvent("token", { text: "답은 **호위" }));
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text'] strong").exists()).toBe(true),
    );
    await wrapper.find("[data-testid='ta-stop']").trigger("click");
    await flushPromises();

    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.attributes("data-status")).toBe("aborted");
    expect(answer.find("[data-testid='markdown-view']").text()).toBe("답은 **호위");
    expect(answer.find(".ta-caret").exists()).toBe(false);
    wrapper.unmount();
  });

  it("출처 slug가 형식에 맞지 않으면 링크 없이 제목만 보여 준다", async () => {
    responder = () =>
      sseResponse([
        sseEvent("meta", { conversation_id: "c", cache_hit: false }),
        sseEvent("token", { text: "답" }),
        sseEvent("sources", [
          { experiment_slug: "../admin", heading: "이상한 출처" },
          { experiment_slug: "Hash Table", heading: "공백 slug" },
          { experiment_slug: "hash-table", heading: "정상 출처" },
        ]),
        sseEvent("done", { tokens_in: 1, tokens_out: 1 }),
      ]);
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    const items = wrapper.findAll("[data-testid='ta-source']");
    expect(items.map((i) => i.text())).toEqual([
      "이상한 출처",
      "공백 slug",
      "정상 출처 · hash-table",
    ]);
    const links = wrapper.findAll("[data-testid='ta-sources'] a");
    expect(links).toHaveLength(1);
    expect(links[0]!.attributes("href")).toBe("/experiments/hash-table");
    wrapper.unmount();
  });

  it("meta를 받은 뒤 멈추면 남은 횟수를 다시 읽는다(서버가 환불하지 않음)", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    expect(wrapper.find("[data-testid='ta-usage']").text()).toContain("30 / 30");
    const callsBefore = vi.mocked(assistantApi.getAiUsage).mock.calls.length;

    await ask(wrapper, "긴 질문");
    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    await vi.waitFor(() => expect(wrapper.find("[data-testid='ta-thinking']").exists()).toBe(true));
    await wrapper.find("[data-testid='ta-stop']").trigger("click");
    await flushPromises();

    expect(vi.mocked(assistantApi.getAiUsage).mock.calls.length).toBe(callsBefore + 1);
    expect(wrapper.find("[data-testid='ta-usage']").text()).toContain("29 / 30");
    wrapper.unmount();
  });

  it("meta 전에 멈추면 사용량을 다시 읽지 않는다", async () => {
    let sse: ControlledSse | null = null;
    responder = (req) => {
      sse = controlledSseResponse(req.signal);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    const callsBefore = vi.mocked(assistantApi.getAiUsage).mock.calls.length;
    await ask(wrapper, "긴 질문");
    await vi.waitFor(() => expect(sse).not.toBeNull());
    await wrapper.find("[data-testid='ta-stop']").trigger("click");
    await flushPromises();
    expect(vi.mocked(assistantApi.getAiUsage).mock.calls.length).toBe(callsBefore);
    wrapper.unmount();
  });

  it("갱신 뒤 다시 보낸 요청도 401이면 세션을 지우고 로그인 안내로 바꾼다", async () => {
    vi.mocked(clientApi.refreshAuthSession).mockImplementation(async () => {
      const next = session({}, "tok-2");
      useAuthStore().setSession(next);
      return next;
    });
    responder = () => jsonErrorResponse(401, "AUTH_TOKEN_INVALID");
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");

    expect(requests).toHaveLength(2);
    const auth = useAuthStore();
    expect(auth.isAuthenticated).toBe(false);
    expect(auth.accessToken).toBeNull();
    expect(wrapper.find("[data-testid='ai-access-notice']").text()).toContain(
      "로그인하면 조교에게 물어볼 수 있어요",
    );
    wrapper.unmount();
  });

  it("S13 패널(panel)에서는 실험 404를 실험 안내로 보여 주고 실험 맥락을 유지한다", async () => {
    responder = () => jsonErrorResponse(404, "NOT_FOUND", "실험을 찾을 수 없어요.");
    const { wrapper } = await mountChat();
    await ask(wrapper, "질문");
    expect(wrapper.find("[data-testid='ta-request-error']").text()).toContain(
      "이 실험을 찾을 수 없어요",
    );
    responder = () => okStream();
    await ask(wrapper, "다시");
    expect(requests[1]!.body.experiment_slug).toBe("cpu-scheduling");
    wrapper.unmount();
  });

  it("기록을 불러오는 동안 대화 영역을 aria-busy로 둔다", async () => {
    let resolve!: (v: assistantApi.TaConversation) => void;
    vi.mocked(assistantApi.getConversation).mockImplementation(
      () => new Promise((r) => (resolve = r)),
    );
    const { wrapper } = await mountChat({
      experimentSlug: null,
      conversationId: "33333333-3333-4333-8333-333333333333",
    });
    expect(wrapper.find("[data-testid='ta-messages']").attributes("aria-busy")).toBe("true");
    resolve({
      conversation_id: "33333333-3333-4333-8333-333333333333",
      experiment_slug: null,
      messages: [{ role: "user", content: "예전 질문", hint_level: 1, cache_hit: false }],
    } as unknown as assistantApi.TaConversation);
    await flushPromises();
    expect(wrapper.find("[data-testid='ta-messages']").attributes("aria-busy")).toBe("false");
    expect(wrapper.find("[data-testid='ta-messages'] [role='status']").exists()).toBe(false);
    wrapper.unmount();
  });
});

describe("TaChat — 자동 스크롤", () => {
  /** jsdom은 레이아웃이 없어 스크롤 크기를 직접 정한다. */
  function fakeScroller(el: HTMLElement, sizes: { scrollHeight: number; clientHeight: number }) {
    Object.defineProperty(el, "scrollHeight", {
      configurable: true,
      get: () => sizes.scrollHeight,
    });
    Object.defineProperty(el, "clientHeight", {
      configurable: true,
      get: () => sizes.clientHeight,
    });
  }

  it("맨 아래 근처일 때만 토큰을 따라 내리고, 새 질문을 보내면 다시 맨 아래로 내린다", async () => {
    const streams: ControlledSse[] = [];
    responder = (req) => {
      const sse = controlledSseResponse(req.signal);
      streams.push(sse);
      return sse.response;
    };
    const { wrapper } = await mountChat();
    const el = wrapper.find("[data-testid='ta-messages']").element as HTMLElement;
    const sizes = { scrollHeight: 1000, clientHeight: 300 };
    fakeScroller(el, sizes);

    await ask(wrapper, "첫 질문");
    expect(el.scrollTop).toBe(1000);

    // 위로 올려 이전 답을 읽는 중
    el.scrollTop = 200;
    el.dispatchEvent(new Event("scroll"));
    sizes.scrollHeight = 1200;
    streams[0]!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    streams[0]!.push(sseEvent("token", { text: "토큰" }));
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text']").exists()).toBe(true),
    );
    await flushPromises();
    expect(el.scrollTop).toBe(200);

    // 다시 맨 아래 근처(48px 이내)로 내리면 따라 내리기를 이어 간다
    el.scrollTop = 1200 - 300 - 40;
    el.dispatchEvent(new Event("scroll"));
    sizes.scrollHeight = 1400;
    streams[0]!.push(sseEvent("token", { text: "더" }));
    await vi.waitFor(() => expect(el.scrollTop).toBe(1400));

    streams[0]!.push(sseEvent("done", { tokens_in: 1, tokens_out: 1 }));
    streams[0]!.close();
    await flushPromises();

    // 위로 올린 상태에서 새 질문을 보내면 강제로 맨 아래로 내린다
    el.scrollTop = 100;
    el.dispatchEvent(new Event("scroll"));
    sizes.scrollHeight = 1600;
    await ask(wrapper, "두 번째 질문");
    expect(el.scrollTop).toBe(1600);
    wrapper.unmount();
  });
});
