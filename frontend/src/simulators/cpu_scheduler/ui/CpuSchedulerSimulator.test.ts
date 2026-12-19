import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import { SIMULATORS } from "@/simulators";

import CpuSchedulerSimulator from "./CpuSchedulerSimulator.vue";

describe("CpuSchedulerSimulator", () => {
  it("한 단계 버튼으로 frame 0→1 진행 시 ready_queue·running·t를 정확히 표시한다", async () => {
    const wrapper = mount(CpuSchedulerSimulator, {
      props: {
        initialConfig: { algorithm: "FCFS" },
      },
    });

    // t = 0: P1 실행 중, 준비 큐 비어 있음
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 0");
    expect(wrapper.find("[data-testid='cpu-running-proc']").text()).toContain("P1");
    expect(wrapper.find("[data-testid='cpu-ready-queue']").text()).toContain("준비 큐 비어 있음");

    // 한 단계 → t = 1: P1 계속 실행 중, P2가 t=1에 도착해 준비 큐에 표시
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 1");
    expect(wrapper.find("[data-testid='cpu-running-proc']").text()).toContain("P1");
    expect(wrapper.find("[data-testid='queue-proc-P2']").text()).toContain("P2");
    expect(wrapper.find("[data-testid='cpu-live-region']").text()).toContain("t=1, P1 실행");
  });

  it("끝까지 실행하면 표시되는 평균 대기·반환 시간이 엔진 계산 결과와 같다", async () => {
    const config = { algorithm: "RR" as const, quantum: 2 };
    const expected = SIMULATORS.cpu_scheduler.run(config);

    const wrapper = mount(CpuSchedulerSimulator, {
      props: { initialConfig: config },
    });

    await wrapper.find("[data-testid='cpu-finish-btn']").trigger("click");

    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe(`t = ${expected.makespan}`);
    expect(wrapper.find("[data-testid='cpu-avg-wait']").text()).toBe(expected.avg_wait.toFixed(2));
    expect(wrapper.find("[data-testid='cpu-avg-turnaround']").text()).toContain(
      expected.avg_turnaround.toFixed(2),
    );
    expect(wrapper.find("[data-testid='cpu-result-table']").exists()).toBe(true);

    // 다른 알고리즘(SJF)과 비교 결과 확인
    const sjfExpected = SIMULATORS.cpu_scheduler.run({ ...config, algorithm: "SJF" });
    await wrapper.find("[data-testid='compare-btn-SJF']").trigger("click");
    expect(wrapper.find("[data-testid='cpu-compare-result']").text()).toContain(
      sjfExpected.avg_wait.toFixed(2),
    );
  });

  it("잘못된 입력(도착 시각 51)이면 오류 안내를 표시하고 실행 버튼을 비활성화한다", async () => {
    const wrapper = mount(CpuSchedulerSimulator);

    const arrivalInput = wrapper.find("[data-testid='proc-arrival-0']");
    await arrivalInput.setValue("51");

    expect(wrapper.find("[data-testid='cpu-config-error']").text()).toContain("arrival");
    expect(wrapper.find("[data-testid='cpu-play-btn']").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-testid='cpu-step-btn']").attributes("disabled")).toBeDefined();
  });

  it("타임 퀀텀 입력은 RR 알고리즘일 때만 표시된다", async () => {
    const wrapper = mount(CpuSchedulerSimulator, {
      props: { initialConfig: { algorithm: "FCFS" } },
    });

    expect(wrapper.find("[data-testid='quantum-control']").exists()).toBe(false);

    await wrapper.find("[data-testid='algo-btn-RR']").trigger("click");
    expect(wrapper.find("[data-testid='quantum-control']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='cpu-quantum-progress']").text()).toBe("퀀텀 1/2");

    await wrapper.find("[data-testid='algo-btn-SJF']").trigger("click");
    expect(wrapper.find("[data-testid='quantum-control']").exists()).toBe(false);
  });

  it("prefers-reduced-motion 설정을 감지해 애니메이션 비활성 속성을 적용한다", () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)",
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      const wrapper = mount(CpuSchedulerSimulator);
      expect(
        wrapper.find("[data-testid='cpu-scheduler-simulator']").attributes("data-reduced-motion"),
      ).toBe("true");
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("프로세스 카드 입력과 삭제 버튼은 프로세스 ID와 보이는 라벨을 포함한 접근성 이름을 가진다", async () => {
    const wrapper = mount(CpuSchedulerSimulator);

    expect(wrapper.find("[data-testid='proc-id-0']").attributes("aria-label")).toBe(
      "프로세스 P1 ID",
    );
    expect(wrapper.find("[data-testid='proc-arrival-0']").attributes("aria-label")).toBe(
      "프로세스 P1 도착 (0~50)",
    );
    expect(wrapper.find("[data-testid='proc-burst-0']").attributes("aria-label")).toBe(
      "프로세스 P1 실행 (1~30)",
    );
    expect(wrapper.find("[data-testid='remove-proc-0']").attributes("aria-label")).toBe("P1 삭제");

    await wrapper.find("[data-testid='proc-id-0']").setValue("PA");
    expect(wrapper.find("[data-testid='proc-id-0']").attributes("aria-label")).toBe(
      "프로세스 PA ID",
    );
    expect(wrapper.find("[data-testid='remove-proc-0']").attributes("aria-label")).toBe("PA 삭제");
  });
});
