import { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "../types";
import type { Buckets, HashKey, HashTableConfig, HashTableResult } from "./engine";

/**
 * 조교에게 보내는 hash_table 상태 (11-experiment-types.md: t, buckets, pending_keys).
 * t = 지금까지 넣은 키 수.
 * 4KB를 넘으면(긴 문자열 키가 많을 때) buckets·pending_keys를 config.keys의 위치(0부터)로 바꾸고
 * `key_format: "index"`로 표시한다.
 */
export interface HashTableState extends SimulatorStateBase<"hash_table", HashTableConfig> {
  buckets: Buckets | number[][];
  pending_keys: HashKey[] | number[];
  key_format: "value" | "index";
}

const byteLength = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

/**
 * 실행 결과의 t번째 단계(0 ≤ t ≤ keys.length) 상태를 simulator_state로 만든다.
 * NaN은 0으로 둔다 (JSON에서 null이 되어 `t: integer ≥ 0` 계약을 어긴다).
 */
export function toSimulatorState(result: HashTableResult, t: number): HashTableState {
  const last = result.frames.length - 1;
  const at = Number.isNaN(t) ? 0 : Math.max(0, Math.min(Math.trunc(t), last));
  const frame = result.frames[at]!;

  const state: HashTableState = {
    type: "hash_table",
    config: result.config,
    t: at,
    buckets: frame.buckets,
    pending_keys: frame.pending_keys,
    key_format: "value",
  };
  if (byteLength(state) <= SIMULATOR_STATE_MAX_BYTES) return state;

  // 키는 중복이 없으므로 위치로 바꿔도 하나로 정해진다
  const position = new Map(result.config.keys.map((k, i) => [`${typeof k}:${String(k)}`, i]));
  const toIndex = (k: HashKey) => position.get(`${typeof k}:${String(k)}`)!;
  return {
    ...state,
    buckets: frame.buckets.map((bucket) => bucket.map(toIndex)),
    pending_keys: frame.pending_keys.map(toIndex),
    key_format: "index",
  };
}
