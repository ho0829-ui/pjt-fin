import { describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";

import { CPU_ALGORITHMS } from "./cpuHelpers";
import { cpuLaneAt, injectProcess } from "./cpuStageModel";

const { run, withDefaults } = SIMULATORS.cpu_scheduler;

describe("cpuStageModel", () => {
  it.each(CPU_ALGORITHMS)("%s: 다 끝난 무대의 대기 시간이 엔진 결과와 같다", (algorithm) => {
    const result = run({ algorithm, quantum: 2, context_switch: 1 });
    const state = cpuLaneAt(result, result.makespan);
    expect(state.finished).toBe(true);
    for (const actor of state.actors) {
      expect(actor.place).toBe("done");
      expect(actor.waited).toBe(result.processes.find(({ id }) => id === actor.id)!.wait);
    }
    expect(state.totalWait / state.actors.length).toBeCloseTo(result.avg_wait);
  });

  it("줄의 맨 앞이 준비 큐의 첫 작업이고, 아직 오지 않은 작업은 무대 밖에 있다", () => {
    const result = run({
      algorithm: "FCFS",
      processes: [
        { id: "A", arrival: 0, burst: 4 },
        { id: "B", arrival: 1, burst: 2 },
        { id: "C", arrival: 2, burst: 2 },
        { id: "D", arrival: 9, burst: 1 },
      ],
    });
    const places = Object.fromEntries(
      cpuLaneAt(result, 2, 0.5).actors.map((a) => [a.id, [a.place, a.order, a.remaining]]),
    );
    expect(places).toEqual({
      A: ["core", 0, 1.5],
      B: ["queue", 0, 2],
      C: ["queue", 1, 2],
      D: ["outside", 0, 1],
    });
  });

  it.each(CPU_ALGORITHMS)("%s: 도중에 작업을 넣어도 지나간 장면은 바뀌지 않는다", (algorithm) => {
    const config = withDefaults({ algorithm, context_switch: 1 });
    const before = run(config);
    for (let tick = 1; tick < before.makespan; tick += 1) {
      const next = injectProcess(config, tick, before.makespan, 1)!;
      const after = run(next);
      expect(after.frames.slice(0, tick + 1)).toEqual(before.frames.slice(0, tick + 1));
    }
  });

  it("작업이 8개이거나 도착 시각이 50을 넘으면 넣지 않는다", () => {
    const config = withDefaults({});
    expect(injectProcess(config, 50, 60, 2)).toBeNull();
    let full = config;
    while (full.processes.length < 8) full = injectProcess(full, 0, 10, 2)!;
    expect(injectProcess(full, 0, 10, 2)).toBeNull();
    expect(new Set(full.processes.map(({ id }) => id)).size).toBe(8);
  });
});
