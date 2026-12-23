import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Component } from "vue";

import type { CpuSchedulerConfig, CpuSchedulerResult } from "@/simulators/cpu_scheduler";

interface StageProps {
  lanes: CpuSchedulerResult[];
  tick: number;
}
/** 무대는 그리지 않고, 화면이 무대에 무엇을 넘기는지만 본다. */
const CpuStage3D = { template: "<div />", props: ["lanes", "tick", "playing", "intervalMs"] };

const EQUAL: CpuSchedulerConfig["processes"] = [1, 2, 3, 4].map((n) => ({
  id: `P${n}`,
  arrival: 0,
  burst: 5,
}));

describe("CPU 3D 무대의 대결", () => {
  let Simulator: Component;
  let wrapper: VueWrapper;

  beforeEach(async () => {
    vi.resetModules();
    vi.stubGlobal("ResizeObserver", class {});
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("min-width"),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    Simulator = (await import("./CpuSchedulerSimulator.vue")).default;
  });

  afterEach(() => {
    wrapper.unmount();
    vi.unstubAllGlobals();
  });

  const open = async (initialConfig: Partial<CpuSchedulerConfig> = {}) => {
    wrapper = mount(Simulator, { props: { initialConfig }, global: { stubs: { CpuStage3D } } });
    await vi.dynamicImportSettled();
    await wrapper.vm.$nextTick();
  };
  const get = (id: string) => wrapper.get(`[data-testid='${id}']`);
  const stage = () => wrapper.getComponent(CpuStage3D).props() as unknown as StageProps;

  it("끝나면 두 줄의 평균 대기 시간을 보여 준다", async () => {
    await open({ algorithm: "RR", quantum: 2 });
    await get("duel-btn-SJF").trigger("click");
    expect(get("cpu-stage-waits").text()).toContain("지금까지 기다린 시간");
    await get("cpu-finish-btn").trigger("click");

    const waits = get("cpu-stage-waits").text();
    expect(waits).toContain("평균 대기 시간");
    expect(waits).toContain("4.00");
    expect(waits).toContain("9.75");
    expect(get("cpu-duel-result").text()).toBe("RR 승! 평균 5.75만큼 덜 기다렸어요");
  });

  it("문맥 교환이 있어 상대가 늦게 끝나면 상대가 끝날 때까지 돌리고, 저장하는 시각은 내 줄의 끝이다", async () => {
    await open({ algorithm: "FCFS", quantum: 2, context_switch: 2, processes: EQUAL });
    await get("duel-btn-RR").trigger("click");
    await get("cpu-finish-btn").trigger("click");

    const [mine, rival] = stage().lanes;
    expect(rival!.makespan).toBeGreaterThan(mine!.makespan);
    expect(stage().tick).toBe(rival!.makespan);
    expect(get("cpu-stage-waits").text()).toContain(rival!.avg_wait.toFixed(2));

    const { getSimulatorState } = wrapper.vm as unknown as {
      getSimulatorState: () => { t: number };
    };
    expect(getSimulatorState().t).toBe(mine!.makespan);

    // 상대를 치우면 내 줄의 끝으로 돌아온다
    await get("duel-btn-RR").trigger("click");
    expect(stage().lanes).toHaveLength(1);
    expect(stage().tick).toBe(mine!.makespan);
    expect(get("cpu-stage-waits").text()).toContain("평균 반환");
  });

  it("숫자를 지우는 동안에도 무대가 사라지지 않는다", async () => {
    await open();
    const before = stage().lanes;
    await get("proc-burst-0").setValue("");
    expect(get("cpu-config-error").text()).not.toBe("");
    expect(wrapper.findComponent(CpuStage3D).exists()).toBe(true);
    expect(stage().lanes).toEqual(before);
    await get("proc-burst-0").setValue("6");
    expect(stage().lanes[0]!.processes[0]!.burst).toBe(6);
  });
});
