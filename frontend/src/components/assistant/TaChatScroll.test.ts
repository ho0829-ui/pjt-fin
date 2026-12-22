import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useAuthStore } from "@/stores/auth";

import TaChat from "./TaChat.vue";
import { controlledSseResponse, sseEvent, type ControlledSse } from "./testing";

vi.mock("@/api/assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/assistant")>();
  return {
    ...actual,
    getAiUsage: vi.fn(async () => ({
      used_today: 0,
      daily_limit: 30,
      remaining: 30,
      ai_mode: "mock",
      budget_exceeded: false,
    })),
  };
});

const CONTENT_HEIGHT = 1000;
const RETRY_HEIGHT = 60;
const CLIENT_HEIGHT = 300;
const RETRY = "[data-testid='ta-retry']";

let sse: ControlledSse;

/** 질문을 보내고 답 일부 뒤 오류 이벤트까지 받은 상태. */
async function mountWithMidStreamError(beforeError?: (el: HTMLElement) => void) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "placeholder",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 1,
      email: "scroll@example.com",
      nickname: "연구원",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
    },
  });
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)*", component: { template: "<div />" } }],
  });
  await router.push("/");
  const wrapper = mount(TaChat, {
    props: { experimentSlug: "cpu-scheduling" },
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  await flushPromises();

  // jsdom은 레이아웃이 없어 스크롤 크기를 정해 준다. "다시 시도"가 보이면 그만큼 길어진다.
  const el = wrapper.get("[data-testid='ta-messages']").element as HTMLElement;
  Object.defineProperty(el, "clientHeight", { configurable: true, get: () => CLIENT_HEIGHT });
  Object.defineProperty(el, "scrollHeight", {
    configurable: true,
    get: () => CONTENT_HEIGHT + (el.querySelector(RETRY) ? RETRY_HEIGHT : 0),
  });

  await wrapper.get("[data-testid='ta-input']").setValue("RR이 뭐예요?");
  await wrapper.get("[data-testid='ta-form']").trigger("submit");
  await flushPromises();
  beforeError?.(el);

  sse.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
  sse.push(sseEvent("token", { text: "RR은" }));
  sse.push(sseEvent("error", { code: "AI_UNAVAILABLE", fallback_hint: "기본 힌트" }));
  await vi.waitFor(() =>
    expect(wrapper.find("[data-testid='ta-unavailable']").exists()).toBe(true),
  );
  await flushPromises();
  return { wrapper, el };
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      sse = controlledSseResponse(init?.signal);
      return sse.response;
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TaChat — 중간 오류 뒤 스크롤", () => {
  it("오류 안내보다 한 박자 늦게 나타나는 '다시 시도' 버튼까지 따라 내린다", async () => {
    const { wrapper, el } = await mountWithMidStreamError();
    await vi.waitFor(() => expect(wrapper.find(RETRY).exists()).toBe(true));
    await flushPromises();
    expect(el.scrollTop).toBe(CONTENT_HEIGHT + RETRY_HEIGHT);
    wrapper.unmount();
  });

  it("위로 올려 읽는 중이면 버튼이 나타나도 끌어내리지 않는다", async () => {
    const { wrapper, el } = await mountWithMidStreamError((scroller) => {
      scroller.scrollTop = 200;
      scroller.dispatchEvent(new Event("scroll"));
    });
    await vi.waitFor(() => expect(wrapper.find(RETRY).exists()).toBe(true));
    await flushPromises();
    expect(el.scrollTop).toBe(200);
    wrapper.unmount();
  });
});
