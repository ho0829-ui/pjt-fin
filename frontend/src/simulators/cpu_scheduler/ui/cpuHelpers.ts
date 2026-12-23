import type { CpuAlgorithm, CpuSchedulerResult, GanttSegment } from "@/simulators/cpu_scheduler";

export const CPU_ALGORITHMS: readonly CpuAlgorithm[] = ["FCFS", "SJF", "SRTF", "RR"];

/** 프로세스마다 정해진 색. 화면과 3D 무대가 같은 색을 쓴다. */
export const PROCESS_COLOR_TOKENS = [
  "--color-building-os",
  "--color-building-hall",
  "--color-building-network",
  "--color-building-db",
  "--color-building-ds",
  "--color-building-control-room",
  "--color-building-lounge",
  "--color-building-conference",
] as const;

export function processColorVar(index: number): string {
  const safeIdx =
    ((index % PROCESS_COLOR_TOKENS.length) + PROCESS_COLOR_TOKENS.length) %
    PROCESS_COLOR_TOKENS.length;
  return `var(${PROCESS_COLOR_TOKENS[safeIdx]!})`;
}

/**
 * RR 실행 중 현재 tick t가 해당 퀀텀의 몇 번째 tick(1..quantum)인지 계산한다.
 */
export function currentQuantumStep(result: CpuSchedulerResult, t: number): number | null {
  if (result.config.algorithm !== "RR") return null;
  const frame = result.frames[t];
  if (!frame?.running) return null;
  const seg = result.gantt.find(
    (s) => s.kind === "run" && s.pid === frame.running && s.start <= t && t < s.end,
  );
  if (!seg) return null;
  return ((t - seg.start) % result.config.quantum) + 1;
}

/**
 * 시각 t까지 발생한 누적 문맥 교환 횟수를 계산한다 (엔진 규칙 3과 동일).
 */
export function contextSwitchesAt(result: CpuSchedulerResult, t: number): number {
  if (t >= result.makespan) return result.context_switches;
  let lastPid: string | null = null;
  let count = 0;
  for (const seg of result.gantt) {
    if (seg.start > t) break;
    if (seg.kind === "idle") {
      if (seg.start < t) {
        lastPid = null;
      }
      continue;
    }
    if (seg.kind === "switch") {
      if (lastPid !== null && lastPid !== seg.to) {
        count += 1;
      }
      lastPid = seg.to;
      continue;
    }
    if (lastPid !== null && lastPid !== seg.pid) {
      count += 1;
    }
    lastPid = seg.pid;
  }
  return count;
}

export interface ClippedGanttSegment {
  key: string;
  kind: GanttSegment["kind"];
  label: string;
  start: number;
  end: number;
  duration: number;
  pid?: string;
}

/**
 * 시각 t까지 진행된 간트 구간을 잘라 반환한다.
 */
export function ganttUpTo(result: CpuSchedulerResult, t: number): ClippedGanttSegment[] {
  const out: ClippedGanttSegment[] = [];
  for (const seg of result.gantt) {
    if (seg.start >= t) break;
    const end = Math.min(seg.end, t);
    const duration = end - seg.start;
    if (duration <= 0) continue;
    if (seg.kind === "run") {
      out.push({
        key: `run-${seg.pid}-${seg.start}`,
        kind: "run",
        label: seg.pid,
        start: seg.start,
        end,
        duration,
        pid: seg.pid,
      });
    } else if (seg.kind === "switch") {
      out.push({
        key: `switch-${seg.to}-${seg.start}`,
        kind: "switch",
        label: "CS",
        start: seg.start,
        end,
        duration,
      });
    } else {
      out.push({
        key: `idle-${seg.start}`,
        kind: "idle",
        label: "IDLE",
        start: seg.start,
        end,
        duration,
      });
    }
  }
  return out;
}

export function buildLiveAnnouncement(result: CpuSchedulerResult, t: number): string {
  if (t >= result.makespan) {
    return `t=${result.makespan}, 모든 프로세스 완료`;
  }
  const frame = result.frames[t];
  if (!frame) return `t=${t}`;
  if (frame.switching_to) {
    return `t=${t}, ${frame.switching_to}로 문맥 교환 중`;
  }
  if (frame.running) {
    return `t=${t}, ${frame.running} 실행`;
  }
  return `t=${t}, CPU 대기 중`;
}

export function buildTimeTicks(makespan: number): number[] {
  if (makespan <= 0) return [0];
  const step = Math.max(1, Math.ceil(makespan / 5));
  const ticks: number[] = [];
  for (let v = 0; v < makespan; v += step) {
    ticks.push(v);
  }
  if (ticks[ticks.length - 1] !== makespan) {
    ticks.push(makespan);
  }
  return ticks;
}
