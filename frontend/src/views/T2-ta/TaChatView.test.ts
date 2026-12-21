import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent } from "vue";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";

import * as assistantApi from "@/api/assistant";
import { ApiError } from "@/api/errors";
import {
  recordRequest,
  sseEvent,
  sseResponse,
  type RecordedRequest,
} from "@/components/assistant/testing";
import { useAuthStore } from "@/stores/auth";

import TaChatView from "./TaChatView.vue";

vi.mock("@/api/assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/assistant")>();
  return { ...actual, getAiUsage: vi.fn(), getConversation: vi.fn() };
});

const Dummy = defineComponent({ template: "<div />" });
const CONV_ID = "22222222-2222-4222-8222-222222222222";

let requests: RecordedRequest[] = [];

async function mountT2(path: string) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "tok",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 3,
      email: "t2@example.com",
      nickname: "단말기",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
    },
  });
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/ta", name: "T2", component: TaChatView },
      { path: "/experiments/:slug", component: Dummy },
      { path: "/errors/ai-budget", name: "E02", component: Dummy },
    ],
  });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(RouterView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

async function ask(wrapper: ReturnType<typeof mount>, text: string): Promise<void> {
  await wrapper.find("[data-testid='ta-input']").setValue(text);
  await wrapper.find("[data-testid='ta-form']").trigger("submit");
  await flushPromises();
}

beforeEach(() => {
  requests = [];
  vi.mocked(assistantApi.getAiUsage).mockResolvedValue({
    used_today: 1,
    daily_limit: 30,
    remaining: 29,
    ai_mode: "mock",
    budget_exceeded: false,
  });
  vi.mocked(assistantApi.getConversation).mockReset();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const req = recordRequest(input, init);
      requests.push(req);
      return sseResponse([
        sseEvent("meta", {
          conversation_id: (req.body.conversation_id as string | null) ?? CONV_ID,
          cache_hit: false,
        }),
        sseEvent("token", { text: "답" }),
        sseEvent("sources", []),
        sseEvent("done", { tokens_in: 1, tokens_out: 1 }),
      ]);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("T2 조교 채팅 화면", () => {
  it("쿼리가 없으면 일반 질문(experiment_slug=null)으로 보낸다", async () => {
    const { wrapper } = await mountT2("/campus/terminal/ta");

    expect(wrapper.find("[data-testid='view-t2']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t2-context']").text()).toContain("일반 CS 질문");
    expect(wrapper.find("[data-testid='ai-mode-badge']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ta-usage']").text()).toContain("29 / 30");

    await ask(wrapper, "프로세스와 스레드 차이?");
    expect(requests[0]!.body).toMatchObject({ experiment_slug: null, conversation_id: null });
    expect(requests[0]!.body).not.toHaveProperty("simulator_state");
    expect(assistantApi.getConversation).not.toHaveBeenCalled();
  });

  it("?experiment=<slug>면 그 실험 맥락으로 보내고 실험 링크를 보여 준다", async () => {
    const { wrapper } = await mountT2("/campus/terminal/ta?experiment=cpu-scheduling");

    const link = wrapper.find("[data-testid='t2-context'] a");
    expect(link.attributes("href")).toBe("/experiments/cpu-scheduling");

    await ask(wrapper, "RR 질문");
    expect(requests[0]!.body.experiment_slug).toBe("cpu-scheduling");
  });

  it("형식이 잘못된 쿼리는 무시한다", async () => {
    const { wrapper } = await mountT2(
      "/campus/terminal/ta?experiment=../admin&conversation=not-a-uuid",
    );
    expect(wrapper.find("[data-testid='t2-context']").text()).toContain("일반 CS 질문");
    expect(assistantApi.getConversation).not.toHaveBeenCalled();
    await ask(wrapper, "질문");
    expect(requests[0]!.body).toMatchObject({ experiment_slug: null, conversation_id: null });
  });

  it("?conversation=<id>면 기록을 불러오고, 그 대화의 실험·ID로 이어서 묻는다", async () => {
    vi.mocked(assistantApi.getConversation).mockResolvedValue({
      conversation_id: CONV_ID,
      experiment_slug: "hash-table",
      messages: [
        {
          id: 1,
          role: "user",
          content: "충돌이 뭐야?",
          hint_level: 1,
          cache_hit: null,
          created_at: "2026-12-20T00:00:00Z",
        },
        {
          id: 2,
          role: "assistant",
          content: "두 키가 **같은 버킷**에 가면 어떻게 될까요?",
          hint_level: 1,
          cache_hit: true,
          created_at: "2026-12-20T00:00:01Z",
        },
      ],
    });

    const { wrapper } = await mountT2(`/campus/terminal/ta?conversation=${CONV_ID}`);

    expect(assistantApi.getConversation).toHaveBeenCalledWith(CONV_ID);
    expect(wrapper.find("[data-testid='ta-message-user']").text()).toContain("충돌이 뭐야?");
    const answer = wrapper.find("[data-testid='ta-message-assistant']");
    expect(answer.find("[data-testid='markdown-view'] strong").text()).toBe("같은 버킷");
    expect(answer.find("[data-testid='ta-cache-hit']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t2-context'] a").attributes("href")).toBe(
      "/experiments/hash-table",
    );

    await ask(wrapper, "이어서 질문");
    expect(requests[0]!.body).toMatchObject({
      experiment_slug: "hash-table",
      conversation_id: CONV_ID,
    });
  });

  it("없는 대화(404)면 안내하고 새 대화로 질문할 수 있다", async () => {
    vi.mocked(assistantApi.getConversation).mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "대화를 찾을 수 없어요." }),
    );
    const { wrapper } = await mountT2(`/campus/terminal/ta?conversation=${CONV_ID}`);

    expect(wrapper.find("[data-testid='ta-history-error']").text()).toContain(
      "대화 기록을 찾을 수 없어요",
    );
    await ask(wrapper, "새 질문");
    expect(requests[0]!.body.conversation_id).toBeNull();
  });

  it("같은 화면에서 쿼리가 바뀌면 새 맥락으로 다시 시작한다", async () => {
    const { wrapper, router } = await mountT2("/campus/terminal/ta?experiment=cpu-scheduling");
    await ask(wrapper, "첫 질문");
    expect(wrapper.findAll("[data-testid='ta-message-assistant']")).toHaveLength(1);

    await router.push("/campus/terminal/ta?experiment=db-index");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='ta-message-assistant']")).toHaveLength(0);
    await ask(wrapper, "인덱스 질문");
    expect(requests[1]!.body).toMatchObject({ experiment_slug: "db-index", conversation_id: null });
  });
});
