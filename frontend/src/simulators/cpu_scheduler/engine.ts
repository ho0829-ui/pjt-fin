import type { CpuSchedulerConfig as CpuSchedulerConfigSchema } from "../config.generated";

/**
 * CPU 스케줄링 시뮬레이터 엔진 (F-SIM, docs/spec/11-experiment-types.md#cpu_scheduler).
 * `run(config) → 결과` 순수 함수. 화면·브라우저 API에 의존하지 않는다
 * (콘텐츠 정답 검증 스크립트가 Node에서 같은 엔진을 쓴다 — D29).
 *
 * 명세에 없는 경계 규칙 (2026-12-10 결정, 명세 반영 요청):
 * 1. 동점: 실행·남은 시간이 같으면 먼저 도착한 쪽, 도착도 같으면 `processes` 목록 순서
 * 2. SRTF: 새 후보의 남은 시간이 실행 중인 것보다 "더 짧을 때만" 선점
 *    (규칙 1과 겹친다: 남은 시간이 같은 후보는 항상 더 늦게 도착했으므로 실행 중인 쪽이 이긴다)
 * 3. 문맥 교환: 프로세스가 끝나거나 빼앗긴 직후 "다른" 프로세스로 넘어갈 때만.
 *    맨 처음 시작, CPU가 쉬었다가 시작, RR에서 자기 자신이 계속 실행할 때는 없음.
 *    문맥 교환 시간은 기다리는 프로세스의 대기 시간에 포함
 * 4. 문맥 교환 중 도착한 프로세스는 큐에서 기다리고, SRTF는 문맥 교환이 끝날 때 선점 여부를 다시 본다
 * 5. 평균값은 반올림하지 않는다 (표시할 때 반올림)
 * 6. 프로세스 id 중복은 에러
 * 명세 규칙: 같은 시각에 새로 도착한 프로세스는 퀀텀이 끝난 프로세스보다 먼저 큐에 들어간다
 */

/** 설정 형식 = openapi 스키마에서 생성된 타입 (손으로 만들지 않는다) */
export type CpuSchedulerConfig = CpuSchedulerConfigSchema;
export type CpuAlgorithm = CpuSchedulerConfig["algorithm"];
export type CpuProcess = CpuSchedulerConfig["processes"][number];

/** 스키마 기본값 (docs/openapi/schemas/experiment-types/cpu_scheduler.json, 테스트로 일치 확인) */
export const DEFAULT_CONFIG: CpuSchedulerConfig = {
  algorithm: "FCFS",
  quantum: 2,
  context_switch: 0,
  processes: [
    { id: "P1", arrival: 0, burst: 14 },
    { id: "P2", arrival: 1, burst: 3 },
    { id: "P3", arrival: 2, burst: 1 },
    { id: "P4", arrival: 3, burst: 1 },
  ],
};

/** 간트 구간 [start, end). kind = 실행 / 문맥 교환 / CPU 쉼 */
export type GanttSegment =
  | { kind: "run"; pid: string; start: number; end: number }
  | { kind: "switch"; to: string; start: number; end: number }
  | { kind: "idle"; start: number; end: number };

export interface ProcessResult {
  id: string;
  arrival: number;
  burst: number;
  /** 처음 CPU를 받은 시각 */
  start: number;
  finish: number;
  /** 반환 시간 = finish - arrival */
  turnaround: number;
  /** 대기 시간 = turnaround - burst */
  wait: number;
}

/** tick 경계 t의 상태 (그 tick을 실행하기 직전, 스케줄링 결정이 끝난 뒤) */
export interface CpuFrame {
  t: number;
  /** 실행 중인 프로세스. 문맥 교환·쉼이면 null */
  running: string | null;
  /** 문맥 교환 중이면 넘어갈 대상 */
  switching_to: string | null;
  /** 준비 큐 (큐 순서) */
  ready_queue: string[];
  /** 남은 실행 시간 (도착한 프로세스만) */
  remaining: Record<string, number>;
}

export interface CpuSchedulerResult {
  /** 기본값을 채운 실제 설정 */
  config: CpuSchedulerConfig;
  gantt: GanttSegment[];
  /** 입력 순서와 같은 순서 */
  processes: ProcessResult[];
  avg_wait: number;
  avg_turnaround: number;
  context_switches: number;
  /** 모든 프로세스가 끝난 시각 */
  makespan: number;
  /** t = 0 … makespan - 1 의 tick별 상태 (한 단계씩 실행·simulator_state용) */
  frames: CpuFrame[];
}

export class CpuSchedulerConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CpuSchedulerConfigError";
  }
}

/** 설정 일부만 줘도 동작하게 기본값을 채운다 (공통 규칙: 모든 필드는 기본값이 있다) */
export function withDefaults(config: Partial<CpuSchedulerConfig> = {}): CpuSchedulerConfig {
  const processes: unknown = config.processes ?? DEFAULT_CONFIG.processes;
  return {
    algorithm: config.algorithm ?? DEFAULT_CONFIG.algorithm,
    quantum: config.quantum ?? DEFAULT_CONFIG.quantum,
    context_switch: config.context_switch ?? DEFAULT_CONFIG.context_switch,
    // 배열이 아니면(콘텐츠 JSON 오류) 그대로 넘겨 validateConfig가 에러를 내게 한다
    processes: Array.isArray(processes)
      ? processes.map((p: CpuSchedulerConfig["processes"][number]) => ({ ...p }))
      : (processes as CpuSchedulerConfig["processes"]),
  };
}

const isIntIn = (v: number, min: number, max: number) =>
  Number.isInteger(v) && v >= min && v <= max;

/** 스키마 범위 + id 중복 검사. 잘못된 설정으로 무한 루프가 돌지 않게 엔진에서도 막는다 */
export function validateConfig(config: CpuSchedulerConfig): void {
  const { algorithm, quantum, context_switch, processes } = config;
  if (!["FCFS", "SJF", "SRTF", "RR"].includes(algorithm)) {
    throw new CpuSchedulerConfigError(`알 수 없는 알고리즘: ${String(algorithm)}`);
  }
  if (!isIntIn(quantum, 1, 10)) throw new CpuSchedulerConfigError("quantum은 1~10 정수");
  if (!isIntIn(context_switch, 0, 3)) {
    throw new CpuSchedulerConfigError("context_switch는 0~3 정수");
  }
  if (!Array.isArray(processes)) throw new CpuSchedulerConfigError("processes는 배열");
  if (processes.length < 1 || processes.length > 8) {
    throw new CpuSchedulerConfigError("프로세스는 1~8개");
  }
  const ids = new Set<string>();
  for (const p of processes) {
    // TS 호출자는 타입으로 막히지만 콘텐츠 JSON(verify-content)은 그대로 들어온다
    if (typeof p.id !== "string" || p.id.trim() === "") {
      throw new CpuSchedulerConfigError("프로세스 id는 비어 있지 않은 문자열");
    }
    if (ids.has(p.id)) throw new CpuSchedulerConfigError(`프로세스 id 중복: ${p.id}`);
    ids.add(p.id);
    if (!isIntIn(p.arrival, 0, 50))
      throw new CpuSchedulerConfigError(`${p.id}: arrival은 0~50 정수`);
    if (!isIntIn(p.burst, 1, 30)) throw new CpuSchedulerConfigError(`${p.id}: burst는 1~30 정수`);
  }
}

interface Proc {
  id: string;
  arrival: number;
  burst: number;
  order: number;
  remaining: number;
  start: number | null;
  finish: number | null;
}

/** 동점 규칙 1: 먼저 도착 → 목록 순서 */
const byArrivalThenOrder = (a: Proc, b: Proc) => a.arrival - b.arrival || a.order - b.order;

function pickNext(algorithm: CpuAlgorithm, queue: Proc[]): Proc | undefined {
  if (queue.length === 0) return undefined;
  if (algorithm === "FCFS" || algorithm === "RR") return queue[0];
  // SJF(비선점): 실행 시간 = 남은 시간, SRTF: 남은 시간 — 둘 다 남은 시간이 가장 짧은 것
  return [...queue].sort((a, b) => a.remaining - b.remaining || byArrivalThenOrder(a, b))[0];
}

/** CPU 스케줄링을 1 tick 단위로 시뮬레이션한다 */
export function run(input: Partial<CpuSchedulerConfig> = {}): CpuSchedulerResult {
  const config = withDefaults(input);
  validateConfig(config);
  const { algorithm, quantum, context_switch: csCost } = config;

  const procs: Proc[] = config.processes.map((p, order) => ({
    ...p,
    order,
    remaining: p.burst,
    start: null,
    finish: null,
  }));
  const arrivalOrder = [...procs].sort(byArrivalThenOrder);

  const queue: Proc[] = [];
  let running = null as Proc | null;
  let quantumLeft = 0;
  let cs = null as { target: Proc; left: number } | null;
  /** 직전에 CPU 문맥을 가진 프로세스. CPU가 쉬면 null (규칙 3) */
  let lastContext = null as Proc | null;
  let contextSwitches = 0;
  let nextArrival = 0;
  let done = 0;

  const ticks: GanttSegment[] = [];
  const frames: CpuFrame[] = [];

  for (let t = 0; done < procs.length; t += 1) {
    // a) 이 시각에 도착한 프로세스를 큐에 넣는다 (퀀텀이 끝난 프로세스보다 먼저 — 명세 규칙)
    while (nextArrival < arrivalOrder.length && arrivalOrder[nextArrival]!.arrival === t) {
      queue.push(arrivalOrder[nextArrival]!);
      nextArrival += 1;
    }

    // b) 문맥 교환이 끝났으면 대상 프로세스가 CPU를 받는다
    if (cs !== null && cs.left === 0) {
      running = cs.target;
      quantumLeft = quantum;
      cs = null;
    }

    if (running !== null) {
      const cur: Proc = running;
      if (cur.remaining === 0) {
        // c) 끝남
        cur.finish = t;
        done += 1;
        lastContext = cur;
        running = null;
      } else if (algorithm === "RR" && quantumLeft === 0) {
        // d) 퀀텀 끝: 기다리는 프로세스가 있으면 큐 뒤로, 없으면 계속 실행
        if (queue.length > 0) {
          queue.push(cur);
          lastContext = cur;
          running = null;
        } else {
          quantumLeft = quantum;
        }
      } else if (algorithm === "SRTF") {
        // e) 더 짧은 프로세스가 있으면 선점 (같으면 선점하지 않음 — 규칙 2)
        const best = pickNext("SRTF", queue);
        if (best && best.remaining < cur.remaining) {
          queue.push(cur);
          lastContext = cur;
          running = null;
        }
      }
    }

    if (done === procs.length) break;

    // f) CPU가 비어 있으면 다음 프로세스를 고른다
    if (running === null && cs === null) {
      const next = pickNext(algorithm, queue);
      if (next) {
        queue.splice(queue.indexOf(next), 1);
        const switching = lastContext !== null && lastContext !== next;
        if (switching) contextSwitches += 1;
        if (switching && csCost > 0) {
          cs = { target: next, left: csCost };
        } else {
          running = next;
          quantumLeft = quantum;
        }
      }
    }

    frames.push({
      t,
      running: running?.id ?? null,
      switching_to: cs?.target.id ?? null,
      ready_queue: queue.map((p) => p.id),
      remaining: Object.fromEntries(
        procs.filter((p) => p.arrival <= t).map((p) => [p.id, p.remaining]),
      ),
    });

    // g) tick 실행
    if (cs !== null) {
      cs.left -= 1;
      ticks.push({ kind: "switch", to: cs.target.id, start: t, end: t + 1 });
    } else if (running !== null) {
      const cur: Proc = running;
      cur.start ??= t;
      cur.remaining -= 1;
      quantumLeft -= 1;
      ticks.push({ kind: "run", pid: cur.id, start: t, end: t + 1 });
    } else {
      lastContext = null; // CPU가 쉬면 다음 시작에는 문맥 교환이 없다 (규칙 3)
      ticks.push({ kind: "idle", start: t, end: t + 1 });
    }
  }

  const results: ProcessResult[] = procs.map((p) => {
    const turnaround = p.finish! - p.arrival;
    return {
      id: p.id,
      arrival: p.arrival,
      burst: p.burst,
      start: p.start!,
      finish: p.finish!,
      turnaround,
      wait: turnaround - p.burst,
    };
  });
  const n = results.length;

  return {
    config,
    gantt: mergeSegments(ticks),
    processes: results,
    avg_wait: results.reduce((s, r) => s + r.wait, 0) / n,
    avg_turnaround: results.reduce((s, r) => s + r.turnaround, 0) / n,
    context_switches: contextSwitches,
    makespan: Math.max(...results.map((r) => r.finish)),
    frames,
  };
}

const sameSegment = (a: GanttSegment, b: GanttSegment) =>
  a.kind === b.kind &&
  (a.kind !== "run" || a.pid === (b as typeof a).pid) &&
  (a.kind !== "switch" || a.to === (b as typeof a).to);

/** 1 tick 구간들을 같은 종류끼리 이어 붙인다 */
export function mergeSegments(ticks: GanttSegment[]): GanttSegment[] {
  const out: GanttSegment[] = [];
  for (const seg of ticks) {
    const last = out[out.length - 1];
    if (last && last.end === seg.start && sameSegment(last, seg)) last.end = seg.end;
    else out.push({ ...seg });
  }
  return out;
}
