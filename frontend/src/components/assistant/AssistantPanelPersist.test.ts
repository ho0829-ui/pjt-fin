import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import * as assistantApi from "@/api/assistant";
import { useAuthStore } from "@/stores/auth";
import { useTaConversationStore } from "@/stores/taConversation";

import AssistantPanel from "./AssistantPanel.vue";
import {
  controlledSseResponse,
  recordRequest,
  sseEvent,
  sseResponse,
  type ControlledSse,
  type RecordedRequest,
} from "./testing";

/**
 * 발견 1(#70): S13 모바일 시트는 닫을 때 패널을 `v-if`로 지운다.
 * 대화(메시지·conversation_id·힌트 단계·진행 중 스트림)는 패널 밖에 남아 다시 열면 이어져야 한다.
 */
vi.mock("@/api/assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/assistant")>();
  return { ...actual, getAiUsage: vi.fn(), getConversation: vi.fn() };
});

const Dummy = { render: () => h("div") };
const CONV_ID = "44444444-4444-4444-8444-444444444444";

let requests: RecordedRequest[] = [];
let streams: ControlledSse[] = [];
let controlled = false;

function finishedStream(text: string, conversationId: string): Response {
  return sseResponse([
    sseEvent("meta", { conversation_id: conversationId, cache_hit: false }),
    sseEvent("token", { text }),
    sseEvent("sources", []),
    sseEvent("done", { tokens_in: 1, tokens_out: 1 }),
  ]);
}

/** S13처럼 시트를 열고 닫을 때 패널을 v-if로 만들고 지우는 자리. */
const SheetHost = defineComponent({
  props: { slug: { type: String, required: true } },
  setup(props, { expose }) {
    const open = ref(true);
    expose({ open });
    return () =>
      open.value
        ? h(AssistantPanel, {
            experimentSlug: props.slug,
            experimentTitle: "CPU 스케줄링 실험실",
            simulatorState: null,
            currentQuestionId: null,
          })
        : h("p", { "data-testid": "sheet-closed" }, "닫힘");
  },
});

type Host = VueWrapper<InstanceType<typeof SheetHost>>;

async function mountHost(slug = "cpu-scheduling"): Promise<{ wrapper: Host; router: Router }> {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "tok",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 11,
      email: "sheet@example.com",
      nickname: "시트",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
    },
  });
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", name: "S13", component: Dummy },
      { path: "/experiments/:slug/result", name: "S14", component: Dummy },
      { path: "/campus", component: Dummy },
      { path: "/errors/ai-budget", name: "E02", component: Dummy },
    ],
  });
  await router.push(`/experiments/${slug}`);
  await router.isReady();
  const wrapper = mount(SheetHost, {
    props: { slug },
    global: { plugins: [pinia, router] },
  }) as Host;
  await flushPromises();
  return { wrapper, router };
}

async function setOpen(wrapper: Host, open: boolean): Promise<void> {
  (wrapper.vm as unknown as { open: boolean }).open = open;
  await flushPromises();
}

async function ask(wrapper: Host, text: string): Promise<void> {
  await wrapper.find("[data-testid='ta-input']").setValue(text);
  await wrapper.find("[data-testid='ta-form']").trigger("submit");
  await flushPromises();
}

function answers(wrapper: Host) {
  return wrapper.findAll("[data-testid='ta-message-assistant']");
}

beforeEach(() => {
  requests = [];
  streams = [];
  controlled = false;
  vi.mocked(assistantApi.getAiUsage).mockResolvedValue({
    used_today: 0,
    daily_limit: 30,
    remaining: 30,
    ai_mode: "mock",
    budget_exceeded: false,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const req = recordRequest(input, init);
      requests.push(req);
      if (controlled) {
        const sse = controlledSseResponse(req.signal);
        streams.push(sse);
        return sse.response;
      }
      return finishedStream(`답 ${requests.length}`, CONV_ID);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AssistantPanel — 시트를 닫았다 열어도 대화가 이어진다", () => {
  it("언마운트 → 다시 마운트해도 메시지·conversation_id·힌트 단계가 남는다", async () => {
    const { wrapper } = await mountHost();

    await ask(wrapper, "1단계 질문");
    await wrapper.find("[data-testid='hint-level-2']").trigger("click");
    await ask(wrapper, "2단계 질문");
    expect(answers(wrapper)).toHaveLength(2);
    expect(requests[1]!.body.conversation_id).toBe(CONV_ID);
    await wrapper.find("[data-testid='ta-input']").setValue("쓰다 만 질문");

    await setOpen(wrapper, false);
    expect(wrapper.find("[data-testid='assistant-panel']").exists()).toBe(false);
    await setOpen(wrapper, true);

    expect(wrapper.findAll("[data-testid='ta-message-user']").map((m) => m.text())).toEqual([
      expect.stringContaining("1단계 질문"),
      expect.stringContaining("2단계 질문"),
    ]);
    expect(answers(wrapper).map((a) => a.text())).toEqual([
      expect.stringContaining("답 1"),
      expect.stringContaining("답 2"),
    ]);
    expect(wrapper.find("[data-testid='hint-level-2']").attributes("aria-pressed")).toBe("true");
    expect((wrapper.find("[data-testid='ta-input']").element as HTMLTextAreaElement).value).toBe(
      "쓰다 만 질문",
    );

    // 3단계(확인 후)로 같은 대화를 이어 묻는다.
    await wrapper.find("[data-testid='hint-level-3']").trigger("click");
    await wrapper.find("[data-testid='hint-level-confirm-yes']").trigger("click");
    await ask(wrapper, "3단계 질문");
    expect(requests[2]!.body).toMatchObject({
      conversation_id: CONV_ID,
      hint_level: 3,
      experiment_slug: "cpu-scheduling",
    });
    expect(answers(wrapper)).toHaveLength(3);
    wrapper.unmount();
  });

  it("답변 중에 닫아도 스트림을 끊지 않고, 다시 열면 이어서 받은 답이 보인다", async () => {
    controlled = true;
    const { wrapper } = await mountHost();
    await ask(wrapper, "긴 질문");
    streams[0]!.push(sseEvent("meta", { conversation_id: CONV_ID, cache_hit: false }));
    streams[0]!.push(sseEvent("token", { text: "앞부분 " }));
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text']").text()).toContain("앞부분"),
    );

    await setOpen(wrapper, false);
    expect(requests[0]!.signal?.aborted).toBe(false);

    // 닫혀 있는 동안 토큰이 더 온다.
    streams[0]!.push(sseEvent("token", { text: "가운데 " }));
    await flushPromises();

    await setOpen(wrapper, true);
    await vi.waitFor(() =>
      expect(wrapper.find("[data-testid='ta-streaming-text']").text()).toContain("앞부분 가운데"),
    );
    expect(wrapper.find("[data-testid='ta-stop']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ta-messages']").attributes("aria-busy")).toBe("true");

    // 다시 연 패널에서 나머지를 받는다.
    streams[0]!.push(sseEvent("token", { text: "끝" }));
    streams[0]!.push(sseEvent("done", { tokens_in: 1, tokens_out: 3 }));
    streams[0]!.close();
    await vi.waitFor(() => expect(answers(wrapper)[0]!.attributes("data-status")).toBe("done"));
    expect(answers(wrapper)[0]!.text()).toContain("앞부분 가운데 끝");
    expect(wrapper.find("[data-testid='ta-stop']").exists()).toBe(false);
    expect(requests[0]!.signal?.aborted).toBe(false);
    wrapper.unmount();
  });

  it("닫혀 있는 동안 답이 끝나도 다시 열면 완성된 답과 다음 질문의 conversation_id가 남아 있다", async () => {
    controlled = true;
    const { wrapper } = await mountHost();
    await ask(wrapper, "질문");
    streams[0]!.push(sseEvent("meta", { conversation_id: CONV_ID, cache_hit: false }));
    await setOpen(wrapper, false);
    streams[0]!.push(sseEvent("token", { text: "닫힌 동안 받은 답" }));
    streams[0]!.push(sseEvent("done", { tokens_in: 1, tokens_out: 1 }));
    streams[0]!.close();
    await flushPromises();

    await setOpen(wrapper, true);
    expect(answers(wrapper)[0]!.attributes("data-status")).toBe("done");
    expect(answers(wrapper)[0]!.text()).toContain("닫힌 동안 받은 답");

    controlled = false;
    await ask(wrapper, "이어서");
    expect(requests[1]!.body.conversation_id).toBe(CONV_ID);
    wrapper.unmount();
  });

  it("다른 실험 slug로 바뀌면 대화를 초기화하고 진행 중 스트림을 끊는다", async () => {
    controlled = true;
    const { wrapper, router } = await mountHost();
    await ask(wrapper, "질문");
    streams[0]!.push(sseEvent("meta", { conversation_id: CONV_ID, cache_hit: false }));
    await flushPromises();

    await router.push("/experiments/hash-table");
    await wrapper.setProps({ slug: "hash-table" });
    await flushPromises();

    expect(requests[0]!.signal?.aborted).toBe(true);
    expect(answers(wrapper)).toHaveLength(0);
    expect(wrapper.find("[data-testid='ta-empty']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='hint-level-1']").attributes("aria-pressed")).toBe("true");

    controlled = false;
    await ask(wrapper, "새 실험 질문");
    expect(requests[1]!.body).toMatchObject({
      experiment_slug: "hash-table",
      conversation_id: null,
    });
    wrapper.unmount();
  });

  it("다른 실험 패널이 마운트되면(경로 이동 없이도) 이전 실험 대화를 버린다", async () => {
    const { wrapper } = await mountHost();
    await ask(wrapper, "질문");
    await setOpen(wrapper, false);
    await wrapper.setProps({ slug: "hash-table" });
    await setOpen(wrapper, true);
    expect(answers(wrapper)).toHaveLength(0);

    await setOpen(wrapper, false);
    await wrapper.setProps({ slug: "cpu-scheduling" });
    await setOpen(wrapper, true);
    expect(answers(wrapper)).toHaveLength(0);
    wrapper.unmount();
  });

  it("S13을 떠나면 보관한 대화를 버리고 스트림을 끊는다. 같은 실험의 쿼리 이동은 유지한다", async () => {
    controlled = true;
    const { wrapper, router } = await mountHost();
    await ask(wrapper, "질문");
    streams[0]!.push(sseEvent("meta", { conversation_id: CONV_ID, cache_hit: false }));
    await flushPromises();
    await setOpen(wrapper, false);

    await router.push("/experiments/cpu-scheduling?tab=quiz");
    expect(requests[0]!.signal?.aborted).toBe(false);
    expect(useTaConversationStore().activeSlug).toBe("cpu-scheduling");

    await router.push("/experiments/cpu-scheduling/result");
    await flushPromises();
    expect(requests[0]!.signal?.aborted).toBe(true);
    expect(useTaConversationStore().activeSlug).toBeNull();

    await router.push("/experiments/cpu-scheduling");
    await setOpen(wrapper, true);
    expect(answers(wrapper)).toHaveLength(0);
    expect(wrapper.find("[data-testid='ta-empty']").exists()).toBe(true);
    wrapper.unmount();
  });

  it("로그아웃하거나 다른 사용자로 바뀌면 보관한 대화를 지운다(토큰 갱신은 유지)", async () => {
    const { wrapper } = await mountHost();
    const auth = useAuthStore();
    const user = { ...auth.me! };
    await wrapper.find("[data-testid='hint-level-2']").trigger("click");
    await ask(wrapper, "질문");
    await setOpen(wrapper, false);

    // 같은 사용자 토큰 갱신
    auth.setSession({
      access_token: "tok-refreshed",
      token_type: "Bearer",
      expires_in: 900,
      user,
    });
    await flushPromises();
    await setOpen(wrapper, true);
    expect(answers(wrapper)).toHaveLength(1);
    await setOpen(wrapper, false);

    auth.clear();
    await flushPromises();
    auth.setSession({
      access_token: "tok-other",
      token_type: "Bearer",
      expires_in: 900,
      user: { ...user, id: 12, email: "other@example.com" },
    });
    await flushPromises();
    await setOpen(wrapper, true);

    expect(answers(wrapper)).toHaveLength(0);
    expect(wrapper.find("[data-testid='hint-level-1']").attributes("aria-pressed")).toBe("true");
    await ask(wrapper, "다른 사용자 질문");
    expect(requests[1]!.body.conversation_id).toBeNull();
    wrapper.unmount();
  });
});
