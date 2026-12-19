import type { SimulatorStateBase } from "../types";
import type { DbIndexConfig, DbIndexResult, PageRange, Phase } from "./engine";

/**
 * 조교에게 보내는 db_index 상태 (11-experiment-types.md: t, visited_pages, path).
 * t = 재생 프레임 번호. visited_pages는 데이터 페이지를 [시작, 끝] 구간으로 줄여 보낸다
 * (rows 1,000,000 · rows_per_page 10이면 10만 페이지라 목록으로는 4KB를 넘는다).
 */
export interface DbIndexState extends SimulatorStateBase<"db_index", DbIndexConfig> {
  phase: Phase;
  visited_pages: PageRange[];
  path: number[];
  leaf_range: PageRange | null;
  pages_read: number;
}

/**
 * 실행 결과의 t번째 프레임(0 ≤ t < frames.length) 상태를 simulator_state로 만든다.
 * NaN은 0으로 둔다 (JSON에서 null이 되어 `t: integer ≥ 0` 계약을 어긴다).
 */
export function toSimulatorState(result: DbIndexResult, t: number): DbIndexState {
  const last = result.frames.length - 1;
  const at = Number.isNaN(t) ? 0 : Math.max(0, Math.min(Math.trunc(t), last));
  const frame = result.frames[at]!;
  return {
    type: "db_index",
    config: result.config,
    t: at,
    phase: frame.phase,
    visited_pages: frame.visited_pages,
    path: frame.path,
    leaf_range: frame.leaf_range,
    pages_read: frame.pages_read,
  };
}
