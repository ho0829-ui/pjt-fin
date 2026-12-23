import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { SIMULATOR_STATE_MAX_BYTES } from "../types";
import {
  type CpuSchedulerConfig,
  CpuSchedulerConfigError,
  DEFAULT_CONFIG,
  type GanttSegment,
  run,
} from "./engine";
import { toSimulatorState } from "./state";

const label = (s: GanttSegment) =>
  s.kind === "run" ? s.pid : s.kind === "switch" ? `CS>${s.to}` : "IDLE";
const gantt = (cfg: Partial<CpuSchedulerConfig>) =>
  run(cfg).gantt.map((s) => `${label(s)}[${s.start},${s.end})`);

/** content/_template.md 오개념 rr-always-fast 설정 */
const EQUAL_FOUR = [1, 2, 3, 4].map((i) => ({ id: `P${i}`, arrival: 0, burst: 4 }));

describe("content/_template.md 기대값 (D29 정답 검증의 기준)", () => {
  it.each([
    ["FCFS", {}, 10.75],
    ["SJF", {}, 9.75],
    ["SRTF", {}, 1.75],
    ["RR", { quantum: 2 }, 4.0],
  ] as const)("템플릿 기본 설정 %s → 평균 대기 %s", (algorithm, extra, expected) => {
    expect(run({ algorithm, ...extra }).avg_wait).toBe(expected);
  });

  it("오개념 rr-always-fast: SJF 6.0, RR(퀀텀 1) 10.5", () => {
    expect(run({ algorithm: "SJF", processes: EQUAL_FOUR }).avg_wait).toBe(6.0);
    expect(run({ algorithm: "RR", quantum: 1, processes: EQUAL_FOUR }).avg_wait).toBe(10.5);
  });

  it("간트 차트가 손 계산과 같다", () => {
    expect(gantt({ algorithm: "FCFS" })).toEqual([
      "P1[0,14)",
      "P2[14,17)",
      "P3[17,18)",
      "P4[18,19)",
    ]);
    expect(gantt({ algorithm: "SJF" })).toEqual([
      "P1[0,14)",
      "P3[14,15)",
      "P4[15,16)",
      "P2[16,19)",
    ]);
    expect(gantt({ algorithm: "SRTF" })).toEqual([
      "P1[0,1)",
      "P2[1,2)",
      "P3[2,3)",
      "P4[3,4)",
      "P2[4,6)",
      "P1[6,19)",
    ]);
    // t=2: 새로 도착한 P3가 퀀텀이 끝난 P1보다 먼저 큐에 들어간다 (명세 규칙)
    expect(gantt({ algorithm: "RR", quantum: 2 })).toEqual([
      "P1[0,2)",
      "P2[2,4)",
      "P3[4,5)",
      "P1[5,7)",
      "P4[7,8)",
      "P2[8,9)",
      "P1[9,19)",
    ]);
  });

  it("프로세스별 대기·반환 시간과 평균 반환 시간", () => {
    const r = run({ algorithm: "FCFS" });
    expect(r.processes.map((p) => [p.id, p.wait, p.turnaround])).toEqual([
      ["P1", 0, 14],
      ["P2", 13, 16],
      ["P3", 15, 16],
      ["P4", 15, 16],
    ]);
    expect(r.avg_turnaround).toBe(15.5);
    expect(r.makespan).toBe(19);
  });
});

describe("기본값·검증", () => {
  it.each([
    ["id가 숫자", { processes: [{ id: 123, arrival: 0, burst: 1 }] }],
    ["id가 공백", { processes: [{ id: "   ", arrival: 0, burst: 1 }] }],
    ["processes가 배열 아님", { processes: { id: "P1" } }],
  ])("콘텐츠 JSON 오류(%s)는 설정 에러", (_, config) => {
    expect(() => run(config as never)).toThrow(CpuSchedulerConfigError);
  });

  it("설정 없이도 동작한다 (스키마 기본값 = FCFS 템플릿)", () => {
    expect(run().avg_wait).toBe(10.75);
    expect(run({ algorithm: "RR" }).config.quantum).toBe(2);
  });

  it("DEFAULT_CONFIG가 openapi 스키마 기본값과 같다", () => {
    const schemaPath = resolve(
      import.meta.dirname,
      "../../../../docs/openapi/schemas/experiment-types/cpu_scheduler.json",
    );
    const { properties } = JSON.parse(readFileSync(schemaPath, "utf-8"));
    expect(DEFAULT_CONFIG).toEqual({
      algorithm: properties.algorithm.default,
      quantum: properties.quantum.default,
      context_switch: properties.context_switch.default,
      processes: properties.processes.default,
    });
  });

  it.each([
    [{ quantum: 0 }, /quantum/],
    [{ context_switch: 4 }, /context_switch/],
    [{ processes: [] }, /1~8/],
    [{ processes: [{ id: "P1", arrival: 0, burst: 0 }] }, /burst/],
    [{ processes: [{ id: "P1", arrival: 51, burst: 1 }] }, /arrival/],
    [
      {
        processes: [
          { id: "P1", arrival: 0, burst: 1 },
          { id: "P1", arrival: 1, burst: 1 },
        ],
      },
      /중복/,
    ],
  ] as const)("잘못된 설정은 에러 %#", (cfg, message) => {
    expect(() => run(cfg as Partial<CpuSchedulerConfig>)).toThrow(CpuSchedulerConfigError);
    expect(() => run(cfg as Partial<CpuSchedulerConfig>)).toThrow(message);
  });

  it("순수 함수: 같은 입력 → 같은 결과, 입력을 바꾸지 않는다", () => {
    const input = structuredClone(DEFAULT_CONFIG);
    const frozen = structuredClone(input);
    expect(run(input)).toEqual(run(input));
    expect(input).toEqual(frozen);
  });
});

describe("경계 규칙 (2026-12-10 결정)", () => {
  it("1. 동점: 같이 도착하면 목록 순서, SJF는 짧은 쪽 먼저", () => {
    const processes = [
      { id: "A", arrival: 0, burst: 2 },
      { id: "B", arrival: 0, burst: 1 },
    ];
    expect(gantt({ algorithm: "FCFS", processes })).toEqual(["A[0,2)", "B[2,3)"]);
    expect(gantt({ algorithm: "SJF", processes })).toEqual(["B[0,1)", "A[1,3)"]);
    // 실행 시간도 같으면 목록 순서 (EQUAL_FOUR: P1 → P4)
    expect(gantt({ algorithm: "SJF", processes: EQUAL_FOUR })[0]).toBe("P1[0,4)");
  });

  it("2. SRTF: 남은 시간이 같으면 선점하지 않는다 (규칙 1의 동점 처리와 같은 결과)", () => {
    const processes = [
      { id: "P1", arrival: 0, burst: 3 },
      { id: "P2", arrival: 1, burst: 2 },
    ];
    expect(gantt({ algorithm: "SRTF", processes })).toEqual(["P1[0,3)", "P2[3,5)"]);
  });

  it("3. 문맥 교환은 다른 프로세스로 넘어갈 때만, 그 시간은 대기 시간에 포함", () => {
    const r = run({ algorithm: "FCFS", context_switch: 1 });
    expect(r.gantt.map(label)).toEqual(["P1", "CS>P2", "P2", "CS>P3", "P3", "CS>P4", "P4"]);
    expect(r.context_switches).toBe(3);
    expect(r.processes.map((p) => p.wait)).toEqual([0, 14, 17, 18]);
    expect(r.avg_wait).toBe(12.25);
  });

  it("3. 처음 시작·쉬었다가 시작·RR에서 혼자 계속 실행할 때는 문맥 교환이 없다", () => {
    const idle = run({
      context_switch: 2,
      processes: [
        { id: "P1", arrival: 0, burst: 2 },
        { id: "P2", arrival: 5, burst: 1 },
      ],
    });
    expect(idle.gantt.map((s) => `${label(s)}[${s.start},${s.end})`)).toEqual([
      "P1[0,2)",
      "IDLE[2,5)",
      "P2[5,6)",
    ]);
    expect(idle.context_switches).toBe(0);

    const alone = run({
      algorithm: "RR",
      quantum: 2,
      context_switch: 1,
      processes: [{ id: "P1", arrival: 0, burst: 5 }],
    });
    expect(alone.gantt.map(label)).toEqual(["P1"]);
    expect(alone.context_switches).toBe(0);
  });

  it("문맥 교환 비용이 0이어도 교환 횟수는 센다", () => {
    expect(run({ algorithm: "FCFS" }).context_switches).toBe(3);
    expect(run({ algorithm: "RR", quantum: 2 }).context_switches).toBe(6);
  });

  it("4. 문맥 교환 중 도착한 더 짧은 프로세스는 교환이 끝날 때 SRTF가 선점한다", () => {
    const r = run({
      algorithm: "SRTF",
      context_switch: 2,
      processes: [
        { id: "P1", arrival: 0, burst: 1 },
        { id: "P2", arrival: 0, burst: 5 },
        { id: "P3", arrival: 2, burst: 1 },
      ],
    });
    expect(r.gantt.map((s) => `${label(s)}[${s.start},${s.end})`)).toEqual([
      "P1[0,1)",
      "CS>P2[1,3)",
      "CS>P3[3,5)",
      "P3[5,6)",
      "CS>P2[6,8)",
      "P2[8,13)",
    ]);
    expect(r.frames[3]).toMatchObject({ running: null, switching_to: "P3", ready_queue: ["P2"] });
  });

  it("5. 평균값은 반올림하지 않는다", () => {
    const r = run({
      processes: [
        { id: "A", arrival: 0, burst: 1 },
        { id: "B", arrival: 0, burst: 1 },
        { id: "C", arrival: 0, burst: 2 },
      ],
    });
    expect(r.avg_wait).toBe((0 + 1 + 2) / 3);
    expect(r.avg_turnaround).toBe((1 + 2 + 4) / 3);
  });
});

/** 재현 가능한 의사 난수 (mulberry32) */
function rng(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let x = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

describe("불변 조건 (무작위 설정 400개)", () => {
  const rand = rng(20261210);
  const int = (min: number, max: number) => min + Math.floor(rand() * (max - min + 1));
  const algorithms = ["FCFS", "SJF", "SRTF", "RR"] as const;
  const configs = Array.from({ length: 400 }, (): CpuSchedulerConfig => ({
    algorithm: algorithms[int(0, 3)]!,
    quantum: int(1, 10),
    context_switch: int(0, 3),
    processes: Array.from({ length: int(1, 8) }, (_, i) => ({
      id: `P${i + 1}`,
      arrival: int(0, 50),
      burst: int(1, 30),
    })),
  }));

  it("간트는 0부터 끝까지 빈틈·겹침 없이 이어지고, 각 프로세스의 실행 합 = burst", () => {
    for (const cfg of configs) {
      const r = run(cfg);
      let cursor = 0;
      const ran: Record<string, number> = {};
      for (const s of r.gantt) {
        expect(s.start).toBe(cursor);
        expect(s.end).toBeGreaterThan(s.start);
        cursor = s.end;
        if (s.kind === "run") ran[s.pid] = (ran[s.pid] ?? 0) + s.end - s.start;
      }
      expect(cursor).toBe(r.makespan);
      expect(r.frames).toHaveLength(r.makespan);
      for (const p of r.processes) {
        expect(ran[p.id]).toBe(p.burst);
        expect(p.start).toBeGreaterThanOrEqual(p.arrival);
        expect(p.wait).toBeGreaterThanOrEqual(0);
        expect(p.turnaround).toBe(p.finish - p.arrival);
      }
    }
  });

  it("문맥 교환 비용 0이면 FCFS·SJF·RR은 간트에 교환 구간이 없다", () => {
    for (const cfg of configs.filter((c) => c.context_switch === 0)) {
      expect(run(cfg).gantt.some((s) => s.kind === "switch")).toBe(false);
    }
  });
});

describe("simulator_state", () => {
  it("t 시점의 큐·실행·남은 시간·지나간 간트를 담는다", () => {
    const state = toSimulatorState(run({ algorithm: "RR", quantum: 2 }), 5);
    expect(state).toMatchObject({
      type: "cpu_scheduler",
      t: 5,
      running: "P1",
      ready_queue: ["P4", "P2"],
      remaining: { P1: 12, P2: 1, P3: 0, P4: 1 },
      gantt: [
        ["P1", 0, 2],
        ["P2", 2, 4],
        ["P3", 4, 5],
      ],
      gantt_from: 0,
    });
    expect(state.config.algorithm).toBe("RR");
    expect(JSON.parse(JSON.stringify(state))).toEqual(state); // 직렬화 가능
  });

  it("끝까지 돌린 뒤에만 화면이 계산한 결과를 담고, 공동으로 오래 기다린 작업을 모두 적는다", () => {
    const rr = run({ algorithm: "RR", quantum: 2 });
    const sjf = run({
      algorithm: "SJF",
      processes: [
        { id: "P1", arrival: 0, burst: 14 },
        { id: "P2", arrival: 1, burst: 3 },
        { id: "P3", arrival: 2, burst: 1 },
        { id: "P4", arrival: 3, burst: 1 },
        { id: "P5", arrival: 4, burst: 6 },
      ],
    });
    expect(toSimulatorState(sjf, sjf.makespan - 1, rr)).not.toHaveProperty("result");
    expect(toSimulatorState(sjf, sjf.makespan)).not.toHaveProperty("rival_result");
    expect(toSimulatorState(sjf, sjf.makespan, rr)).toMatchObject({
      result: {
        algorithm: "SJF",
        avg_wait: 10.8,
        wait: { P1: 0, P2: 15, P3: 12, P4: 12, P5: 15 },
        longest_wait: ["P2", "P5"],
      },
      rival_result: { algorithm: "RR", avg_wait: 4 },
    });
  });

  it("문맥 교환 중에는 교환 대상을 switching_to로 담는다 (FCFS, context_switch 2, t=14)", () => {
    const state = toSimulatorState(run({ algorithm: "FCFS", context_switch: 2 }), 14);
    expect(state).toMatchObject({
      t: 14,
      running: null,
      switching_to: "P2",
      ready_queue: ["P3", "P4"],
      gantt: [["P1", 0, 14]],
    });
    // P2는 어딘가에 반드시 보인다
    const visible = [state.running, state.switching_to, ...state.ready_queue];
    expect(visible).toContain("P2");
  });

  it("교환 중이 아니면 switching_to는 null", () => {
    expect(toSimulatorState(run({ algorithm: "RR", quantum: 2 }), 5).switching_to).toBeNull();
  });

  it.each([
    [Number.NaN, 0],
    [-3, 0],
    [2.9, 2],
    [Number.POSITIVE_INFINITY, "makespan"],
  ] as const)("t=%s → 0 이상 정수로 고정 (JSON에서 null이 되지 않게)", (t, expected) => {
    const r = run();
    const state = toSimulatorState(r, t);
    const want = expected === "makespan" ? r.makespan : expected;
    expect(state.t).toBe(want);
    expect(JSON.parse(JSON.stringify(state)).t).toBe(want);
  });

  it("끝난 뒤(t = makespan)에는 모두 남은 시간 0", () => {
    const r = run();
    const state = toSimulatorState(r, 999);
    expect(state.t).toBe(r.makespan);
    expect(state.remaining).toEqual({ P1: 0, P2: 0, P3: 0, P4: 0 });
    expect(state.running).toBeNull();
  });

  it("최대 크기 설정에서도 4KB 이내 (오래된 간트부터 생략)", () => {
    const r = run({
      algorithm: "RR",
      quantum: 1,
      context_switch: 3,
      processes: Array.from({ length: 8 }, (_, i) => ({ id: `P${i + 1}`, arrival: 0, burst: 30 })),
    });
    const state = toSimulatorState(r, r.makespan);
    const bytes = new TextEncoder().encode(JSON.stringify(state)).length;
    expect(bytes).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    expect(state.gantt_from).toBeGreaterThan(0);
    expect(state.gantt.at(-1)?.[2]).toBe(r.makespan);
  });
});
