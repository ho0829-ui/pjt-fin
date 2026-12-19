/**
 * 조교 요청에 실어 보내는 시뮬레이터 상태 (docs/spec/11-experiment-types.md 공통 규칙).
 * `{ type, config, t, ...타입별 진행 상태 }` — JSON 직렬화 가능, 4KB 이내.
 */
export interface SimulatorStateBase<TType extends string, TConfig> {
  type: TType;
  config: TConfig;
  /** 현재 tick */
  t: number;
}

/** simulator_state 직렬화 크기 상한 (바이트) */
export const SIMULATOR_STATE_MAX_BYTES = 4096;
