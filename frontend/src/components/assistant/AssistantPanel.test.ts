import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";
import type { PanelSimulatorState } from "@/simulators/simulatorState";

import AssistantPanel from "./AssistantPanel.vue";

describe("AssistantPanel (placeholder)", () => {
  it("cpu_scheduler 시뮬레이터 상태를 한 줄 요약으로 표시한다", () => {
    const state = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }),
      7,
    );
    const wrapper = mount(AssistantPanel, {
      props: {
        experimentSlug: "cpu-scheduling",
        simulatorState: state,
        currentQuestionId: null,
      },
    });

    expect(wrapper.find("[data-testid='assistant-status']").text()).toBe("조교 연결 준비 중");
    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toBe(
      "지금 보고 있는 화면: RR · 퀀텀 2 · t=7",
    );
  });

  it("panel 상태와 현재 보고 있는 퀴즈 문항 ID를 함께 표시한다", () => {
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

    const wrapper = mount(AssistantPanel, {
      props: {
        experimentSlug: "os-basics",
        simulatorState: panelState,
        currentQuestionId: 101,
      },
    });

    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toBe(
      "지금 보고 있는 화면: 단계 카드 · 2 / 3",
    );
    expect(wrapper.find("[data-testid='assistant-question-id']").text()).toContain("101");
  });
});
