import { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "../types";
import type { Packet, RequestNo, Stage, UrlJourneyConfig, UrlJourneyResult } from "./engine";

/**
 * 조교에게 보내는 url_journey 상태 (11-experiment-types.md: t, stage, packets).
 * t = 경과 시간(ms). packets = 지금 단계에서 t까지 보낸 메시지.
 * 4KB를 넘으면(손실로 재전송이 많을 때) 오래된 메시지부터 빼고 뺀 개수를 `packets_omitted`에 적는다.
 */
export interface UrlJourneyState extends SimulatorStateBase<"url_journey", UrlJourneyConfig> {
  /** 모든 단계가 끝났으면 "done" */
  stage: Stage | "done";
  /** 지금 처리 중인 요청 (끝났으면 null) */
  request: RequestNo | null;
  packets: Packet[];
  packets_omitted: number;
}

const byteLength = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

/**
 * 실행 결과의 t ms(0 ≤ t ≤ total_ms) 시점 상태를 simulator_state로 만든다.
 * NaN은 0으로 둔다 (JSON에서 null이 되어 `t: integer ≥ 0` 계약을 어긴다).
 */
export function toSimulatorState(result: UrlJourneyResult, t: number): UrlJourneyState {
  const at = Number.isNaN(t) ? 0 : Math.max(0, Math.min(Math.trunc(t), result.total_ms));
  const span = result.timeline.find((s) => s.start_ms <= at && at < s.end_ms);
  const packets = span
    ? result.packets.filter(
        (p) => p.request === span.request && p.stage === span.stage && p.sent_ms <= at,
      )
    : [];

  const state: UrlJourneyState = {
    type: "url_journey",
    config: result.config,
    t: at,
    stage: span?.stage ?? "done",
    request: span?.request ?? null,
    packets,
    packets_omitted: 0,
  };
  while (state.packets.length > 0 && byteLength(state) > SIMULATOR_STATE_MAX_BYTES) {
    state.packets = state.packets.slice(1);
    state.packets_omitted += 1;
  }
  return state;
}
