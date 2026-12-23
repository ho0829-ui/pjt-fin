import type { CpuSchedulerConfig, CpuSchedulerResult } from "@/simulators/cpu_scheduler";

/** 어느 시각에 작업 하나가 놓인 자리와 상태. 3D 무대는 이 값만 보고 그린다. */
export interface CpuActor {
  id: string;
  /** 처음 목록에서의 순서(색을 정한다) */
  index: number;
  place: "outside" | "queue" | "core" | "done";
  /** 같은 자리 안에서의 순서. 줄에서는 0이 맨 앞이다. */
  order: number;
  remaining: number;
  /** 지금까지 기다린 시간 */
  waited: number;
}

export interface CpuLaneState {
  actors: CpuActor[];
  switching: boolean;
  running: string | null;
  finished: boolean;
  /** 모든 작업이 지금까지 기다린 시간의 합 */
  totalWait: number;
}

/** 시각 t에서의 무대. 진행 비율 fraction(0~1)만큼 실행 중인 작업을 더 줄여 매끄럽게 잇는다. */
export function cpuLaneAt(result: CpuSchedulerResult, t: number, fraction = 0): CpuLaneState {
  const finished = t >= result.makespan;
  const frame = finished ? null : (result.frames[t] ?? null);
  const done = result.processes
    .filter((process) => process.finish <= t)
    .sort((a, b) => a.finish - b.finish)
    .map((process) => process.id);
  let totalWait = 0;

  const actors = result.processes.map((process, index): CpuActor => {
    const left = finished ? 0 : (frame?.remaining[process.id] ?? process.burst);
    const running = frame?.running === process.id;
    const queueOrder = frame?.ready_queue.indexOf(process.id) ?? -1;
    const doneOrder = done.indexOf(process.id);
    const place =
      doneOrder >= 0
        ? "done"
        : running || frame?.switching_to === process.id
          ? "core"
          : process.arrival <= t
            ? "queue"
            : "outside";
    const until = doneOrder >= 0 ? process.finish : t;
    const waited =
      place === "outside" ? 0 : Math.max(0, until - process.arrival - (process.burst - left));
    totalWait += waited;
    return {
      id: process.id,
      index,
      place,
      order: doneOrder >= 0 ? doneOrder : Math.max(0, queueOrder),
      remaining: running ? Math.max(0, left - fraction) : left,
      waited,
    };
  });

  return {
    actors,
    switching: Boolean(frame?.switching_to),
    running: frame?.running ?? null,
    finished,
    totalWait,
  };
}

export const MAX_ARRIVAL = 50;
export const MAX_PROCESSES = 8;

/**
 * 실행 도중에 새 작업을 넣는다. 도착 시각을 지금보다 뒤로 두므로 이미 지나간 장면은 바뀌지 않는다.
 * 더 넣을 수 없으면 null
 */
export function injectProcess(
  config: CpuSchedulerConfig,
  tick: number,
  makespan: number,
  burst: number,
): CpuSchedulerConfig | null {
  if (config.processes.length >= MAX_PROCESSES) return null;
  const arrival = tick === 0 || tick >= makespan ? tick : tick + 1;
  if (arrival > MAX_ARRIVAL) return null;
  const used = new Set(config.processes.map((process) => process.id));
  let number = config.processes.length + 1;
  while (used.has(`P${number}`)) number += 1;
  return {
    ...config,
    processes: [
      ...config.processes.map((process) => ({ ...process })),
      { id: `P${number}`, arrival, burst },
    ],
  };
}
