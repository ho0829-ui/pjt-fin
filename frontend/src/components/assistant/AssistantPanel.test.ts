import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import * as assistantApi from "@/api/assistant";
import { SIMULATORS } from "@/simulators";
import type { PanelSimulatorState } from "@/simulators/simulatorState";
import { useAuthStore } from "@/stores/auth";

import AssistantPanel from "./AssistantPanel.vue";
import { recordRequest, sseEvent, sseResponse, type RecordedRequest } from "./testing";

vi.mock("@/api/assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/assistant")>();
  return { ...actual, getAiUsage: vi.fn(), getConversation: vi.fn() };
});

const Dummy = defineComponent({ template: "<div />" });

let requests: RecordedRequest[] = [];

async function mountPanel(props: InstanceType<typeof AssistantPanel>["$props"]) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "tok",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 7,
      email: "panel@example.com",
      nickname: "패널",
      role: "user",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-01T00:00:00Z",
    },
  });
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", component: Dummy },
      { path: "/errors/ai-budget", name: "E02", component: Dummy },
    ],
  });
  await router.push("/experiments/cpu-scheduling");
  await router.isReady();
  const wrapper = mount(AssistantPanel, { props, global: { plugins: [pinia, router] } });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  requests = [];
  vi.mocked(assistantApi.getAiUsage).mockResolvedValue({
    used_today: 0,
    daily_limit: 30,
    remaining: 30,
    ai_mode: "live",
    budget_exceeded: false,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      requests.push(recordRequest(input, init));
      return sseResponse([
        sseEvent("meta", { conversation_id: "c", cache_hit: false }),
        sseEvent("token", { text: "어떤 순서로 실행될까요?" }),
        sseEvent("sources", []),
        sseEvent("done", { tokens_in: 1, tokens_out: 1 }),
      ]);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AssistantPanel", () => {
  it("cpu_scheduler 상태를 한 줄로 요약하고, 질문에 slug와 시뮬레이터 상태를 싣는다", async () => {
    const state = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }),
      7,
    );
    const wrapper = await mountPanel({
      experimentSlug: "cpu-scheduling",
      experimentTitle: "CPU 스케줄링 실험실",
      simulatorState: state,
      currentQuestionId: null,
    });

    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toBe(
      "지금 보고 있는 화면: RR · 퀀텀 2 · t=7",
    );
    expect(wrapper.find("[data-testid='ta-chat']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ai-mode-badge']").exists()).toBe(false);

    await wrapper.find("[data-testid='ta-input']").setValue("RR이 왜 느려?");
    await wrapper.find("[data-testid='ta-form']").trigger("submit");
    await flushPromises();

    expect(requests).toHaveLength(1);
    expect(requests[0]!.body.experiment_slug).toBe("cpu-scheduling");
    expect(requests[0]!.body.simulator_state).toEqual(JSON.parse(JSON.stringify(state)));
    expect(wrapper.find("[data-testid='ta-message-assistant']").text()).toContain(
      "어떤 순서로 실행될까요?",
    );
  });

  it("panel 상태와 예측 퀴즈를 보는 중임을 DB 번호·slug 없이 표시하고, 상태가 없으면 simulator_state를 빼고 보낸다", async () => {
    const panelState: PanelSimulatorState = {
      type: "panel",
      config: {
        steps: [
          { title: "1", body: "a" },
          { title: "2", body: "b" },
          { title: "3", body: "c" },
        ],
      },
      t: 0,
      step: 1,
    };

    const wrapper = await mountPanel({
      experimentSlug: "os-basics",
      experimentTitle: "운영체제 기초",
      simulatorState: panelState,
      currentQuestionId: 101,
    });

    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toBe(
      "지금 보고 있는 화면: 단계 카드 · 2 / 3",
    );
    expect(wrapper.find("[data-testid='assistant-question-id']").text()).toBe(
      "보고 있는 문항: 예측 퀴즈",
    );

    await wrapper.setProps({ simulatorState: null });
    expect(wrapper.find("[data-testid='assistant-state-empty']").text()).toBe(
      "지금 보고 있는 화면: 운영체제 기초",
    );
    expect(wrapper.text()).not.toMatch(/101|os-basics/);

    await wrapper.find("[data-testid='ta-input']").setValue("단계 카드 질문");
    await wrapper.find("[data-testid='ta-form']").trigger("submit");
    await flushPromises();
    expect(requests[0]!.body.experiment_slug).toBe("os-basics");
    expect(requests[0]!.body).not.toHaveProperty("simulator_state");
  });

  it("다른 실험으로 바뀌면 대화를 새로 시작한다", async () => {
    const wrapper = await mountPanel({
      experimentSlug: "cpu-scheduling",
      experimentTitle: "CPU 스케줄링 실험실",
      simulatorState: null,
      currentQuestionId: null,
    });
    await wrapper.find("[data-testid='ta-input']").setValue("첫 질문");
    await wrapper.find("[data-testid='ta-form']").trigger("submit");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='ta-message-assistant']")).toHaveLength(1);

    await wrapper.setProps({ experimentSlug: "hash-table" });
    await flushPromises();
    expect(wrapper.findAll("[data-testid='ta-message-assistant']")).toHaveLength(0);

    await wrapper.find("[data-testid='ta-input']").setValue("새 실험 질문");
    await wrapper.find("[data-testid='ta-form']").trigger("submit");
    await flushPromises();
    expect(requests[1]!.body).toMatchObject({
      experiment_slug: "hash-table",
      conversation_id: null,
    });
  });
});
