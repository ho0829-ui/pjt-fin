import type { PanelConfig } from "./config.generated";
import { INDEX_OPTIONS, QUERY_OPTIONS } from "./db_index/ui/dbIndexLabels";
import { COLLISION_LABELS, HASH_LABELS } from "./hash_table/ui/hashTableLabels";
import type { SimulatorTypeKey, SimulatorTypes } from "./index";
import { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "./types";
import { STAGE_LABELS } from "./url_journey/ui/urlJourneyLabels";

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

const DONE_LABEL = "완료";

/** 라운지 첨부는 서버가 config 값을 검사하지 않으므로, 이름표에 없는 값은 받은 그대로 보여 준다 */
function labelOf(labels: Record<string, string>, value: string): string {
  return Object.hasOwn(labels, value) ? labels[value]! : value;
}

function optionLabel(
  options: ReadonlyArray<{ value: string; label: string }>,
  value: string,
): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

/**
 * 조교 패널과 라운지 첨부에 표시하는 현재 상태 한 줄 요약. 이름은 각 시뮬레이터 화면과 같다.
 * 예: `RR · 퀀텀 2 · t=7`, `B+트리 · 범위 조회 · 읽은 페이지 12`, `단계 카드 · 2 / 4`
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
      const stage = state.stage === "done" ? DONE_LABEL : labelOf(STAGE_LABELS, state.stage);
      return `${proto} · ${stage} · t=${state.t}ms`;
    }
    case "db_index": {
      const index = optionLabel(INDEX_OPTIONS, state.config.index);
      const query = optionLabel(QUERY_OPTIONS, state.config.query);
      return `${index} · ${query} · 읽은 페이지 ${state.pages_read}`;
    }
    case "hash_table": {
      const hash = labelOf(HASH_LABELS, state.config.hash);
      const collision = labelOf(COLLISION_LABELS, state.config.collision);
      return `${hash} · ${collision} · t=${state.t}`;
    }
    case "panel": {
      const total = Array.isArray(state.config?.steps) ? state.config.steps.length : 0;
      const current = total > 0 ? Math.min(state.step + 1, total) : state.step + 1;
      return total > 0 ? `단계 카드 · ${current} / ${total}` : `단계 카드 · ${current}`;
    }
  }
}
