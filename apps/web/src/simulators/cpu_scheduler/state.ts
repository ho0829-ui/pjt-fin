import { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "../types";
import type { CpuSchedulerConfig, CpuSchedulerResult, GanttSegment } from "./engine";

/** 간트 구간 압축 표기 [라벨, 시작, 끝). 라벨 = 프로세스 id | "CS"(문맥 교환) | "IDLE" */
export type CompactSegment = [label: string, start: number, end: number];

/**
 * 조교에게 보내는 cpu_scheduler 상태 (11-experiment-types.md: t, ready_queue, running, remaining, gantt).
 * 4KB를 넘으면 오래된 간트 구간부터 버리고 `gantt_from`에 버린 구간 수를 적는다.
 */
export interface CpuSchedulerState extends SimulatorStateBase<"cpu_scheduler", CpuSchedulerConfig> {
  ready_queue: string[];
  running: string | null;
  /** 문맥 교환 중이면 교환 대상 프로세스 (큐에서 이미 빠져 running·ready_queue에 없다) */
  switching_to: string | null;
  remaining: Record<string, number>;
  gantt: CompactSegment[];
  /** 앞에서 생략한 간트 구간 수 (0 = 생략 없음) */
  gantt_from: number;
}

const compact = (s: GanttSegment): CompactSegment => [
  s.kind === "run" ? s.pid : s.kind === "switch" ? "CS" : "IDLE",
  s.start,
  s.end,
];

const byteLength = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

/**
 * 실행 결과의 시각 t(0 ≤ t ≤ makespan) 상태를 simulator_state로 만든다.
 * NaN은 0으로 둔다 (JSON에서 null이 되어 `t: integer ≥ 0` 계약을 어긴다).
 */
export function toSimulatorState(result: CpuSchedulerResult, t: number): CpuSchedulerState {
  const at = Number.isNaN(t) ? 0 : Math.max(0, Math.min(Math.trunc(t), result.makespan));
  const frame = result.frames[at];
  const finished = Object.fromEntries(result.processes.map((p) => [p.id, 0]));

  // t까지 지나간 간트만 (진행 중인 구간은 t에서 자른다)
  const gantt = result.gantt
    .filter((s) => s.start < at)
    .map((s) => compact({ ...s, end: Math.min(s.end, at) }));

  const state: CpuSchedulerState = {
    type: "cpu_scheduler",
    config: result.config,
    t: at,
    ready_queue: frame?.ready_queue ?? [],
    running: frame?.running ?? null,
    switching_to: frame?.switching_to ?? null,
    remaining: frame?.remaining ?? finished,
    gantt,
    gantt_from: 0,
  };

  while (state.gantt.length > 0 && byteLength(state) > SIMULATOR_STATE_MAX_BYTES) {
    state.gantt.shift();
    state.gantt_from += 1;
  }
  return state;
}
