import { isSimulatorTypeKey, SIMULATORS } from "@/simulators";
import type { PanelConfig } from "@/simulators/config.generated";
import type { SimulatorState } from "@/simulators/simulatorState";

import type { ResolvedStartState } from "./configPriority";
import type { SimulatorMetricsSummary } from "./quizTypes";

export interface RestoredSimulator {
  state: SimulatorState;
  metrics: SimulatorMetricsSummary | null;
}

/** 시뮬레이터 화면이 알려 주는 것과 같은 지표를 엔진으로 계산한다. */
function runEngine(typeKey: string, config: object, tick: number): RestoredSimulator | null {
  switch (typeKey) {
    case "cpu_scheduler": {
      const { run, toSimulatorState } = SIMULATORS.cpu_scheduler;
      const result = run(config);
      const { avg_wait, avg_turnaround, context_switches } = result;
      return {
        state: toSimulatorState(result, tick),
        metrics: { avg_wait, avg_turnaround, context_switches },
      };
    }
    case "url_journey": {
      const { run, toSimulatorState } = SIMULATORS.url_journey;
      const result = run(config);
      return {
        state: toSimulatorState(result, tick),
        metrics: {
          total_ms: result.total_ms,
          request_1_ms: result.requests[0]?.ms ?? 0,
          request_2_ms: result.requests[1]?.ms ?? 0,
          retransmissions: result.retransmissions,
        },
      };
    }
    case "db_index": {
      const { run, toSimulatorState } = SIMULATORS.db_index;
      const result = run(config);
      const { pages_read, relative_time } = result;
      return { state: toSimulatorState(result, tick), metrics: { pages_read, relative_time } };
    }
    case "hash_table": {
      const { run, toSimulatorState } = SIMULATORS.hash_table;
      const result = run(config);
      const { collisions, avg_probe, rehashes } = result;
      return {
        state: toSimulatorState(result, tick),
        metrics: { collisions, avg_probe, rehashes },
      };
    }
  }
  return null;
}

/**
 * 이어서 하기로 ③ 문제부터 열면 시뮬레이터 화면이 뜨지 않는다. 그래도 조교와 ④ 결과가
 * 하던 실험을 알 수 있게 저장된 설정에서 상태와 지표를 다시 만든다.
 * 저장된 실험 설정이 없거나(답만 저장된 예전 기록) 계산할 수 없으면 null이다.
 */
export function restoreSimulator(
  typeKey: string,
  start: ResolvedStartState,
): RestoredSimulator | null {
  if (start.source !== "last_state") return null;
  if (typeKey === "panel") {
    const config = start.config as PanelConfig;
    return { state: { type: "panel", config, t: 0, step: start.initialPanelStep }, metrics: null };
  }
  if (!isSimulatorTypeKey(typeKey)) return null;
  try {
    return runEngine(typeKey, start.config as object, start.initialTick);
  } catch {
    return null;
  }
}
