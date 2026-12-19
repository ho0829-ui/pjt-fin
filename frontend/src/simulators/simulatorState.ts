import type { PanelConfig } from "./config.generated";
import type { SimulatorTypeKey, SimulatorTypes } from "./index";
import { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "./types";

/**
 * panel 타입(단계 카드) 시뮬레이터 상태 (11-experiment-types.md#panel).
 * `{ type: "panel", config, t: 0, step }`
 */
export interface PanelSimulatorState extends SimulatorStateBase<"panel", PanelConfig> {
  step: number;
}

/**
 * 조교 패널·진행 저장·라운지 질문 첨부에 공용으로 쓰는 시뮬레이터 상태 유니온.
 * 4종 엔진 상태 + panel 상태를 합친다.
 */
export type SimulatorState = SimulatorTypes[SimulatorTypeKey]["state"] | PanelSimulatorState;

export function stateByteLength(value: unknown): number {
  return new TextEncoder().encode(JSON.stringify(value)).length;
}

export function isStateWithinByteLimit(value: unknown): boolean {
  return stateByteLength(value) <= SIMULATOR_STATE_MAX_BYTES;
}

/**
 * 조교 패널 상단에 표시하는 현재 상태 한 줄 요약.
 * 예: `RR · 퀀텀 2 · t=7`, `단계 카드 · 2 / 4`
 */
export function formatSimulatorStateSummary(state: SimulatorState): string {
  switch (state.type) {
    case "cpu_scheduler": {
      const { algorithm, quantum } = state.config;
      const parts: string[] = [algorithm];
      if (algorithm === "RR") {
        parts.push(`퀀텀 ${quantum}`);
      }
      parts.push(`t=${state.t}`);
      return parts.join(" · ");
    }
    case "url_journey": {
      const proto = state.config.https ? `TLS ${state.config.tls_version}` : "HTTP";
      return `${proto} · ${state.stage} · t=${state.t}ms`;
    }
    case "db_index":
      return `${state.config.index} · ${state.config.query} · 읽은 페이지 ${state.pages_read}`;
    case "hash_table":
      return `${state.config.hash} · ${state.config.collision} · t=${state.t}`;
    case "panel": {
      const total = Array.isArray(state.config?.steps) ? state.config.steps.length : 0;
      const current = total > 0 ? Math.min(state.step + 1, total) : state.step + 1;
      return total > 0 ? `단계 카드 · ${current} / ${total}` : `단계 카드 · ${current}`;
    }
  }
}
