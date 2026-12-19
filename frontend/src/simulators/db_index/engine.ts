import type { DbIndexConfig as DbIndexConfigSchema } from "../config.generated";

/**
 * DB 인덱스 시뮬레이터 엔진 (F-SIM, docs/spec/11-experiment-types.md#db_index).
 * `run(config) → 결과` 순수 함수. 화면·브라우저 API에 의존하지 않는다
 * (콘텐츠 정답 검증 스크립트가 Node에서 같은 엔진을 쓴다 — D29).
 *
 * 명세에 없는 규칙 (2026-12-10 결정, 명세 반영 요청):
 * 1. 테이블: id = 1 … rows, id 순서대로 데이터 페이지에 담긴다.
 *    데이터 페이지 수 P = ceil(rows / rows_per_page), 행 위치 i(0부터)의 페이지 = floor(i / rows_per_page)
 * 2. B+트리: 리프 하나에 키 fanout개. 리프 수 = ceil(rows / fanout), 위 레벨 노드 수 = ceil(아래 / fanout),
 *    노드가 1개가 될 때까지. 높이 = 레벨 수 (루트·리프 포함). index = none이면 높이 0
 * 3. index = none: point·range 모두 전체 스캔 = P페이지 순차 읽기
 *    (id가 유일한지 모르므로 찾아도 멈추지 않는다)
 * 4. index = btree, point: 루트→리프 높이만큼 + 데이터 1페이지
 * 5. index = btree, range: 결과 행 수 k = ceil(rows × selectivity) (1 ≤ k ≤ rows, 부동소수 오차 보정).
 *    루트→첫 리프 높이만큼 + 이어지는 리프 (걸친 리프 수 − 1) + 데이터 k페이지.
 *    보조 인덱스 + 버퍼 캐시 없음: 결과 행마다 데이터 페이지를 1번씩 읽는다 (같은 페이지여도 다시 읽음)
 * 6. 상대 소요 시간 = 순차 읽기 × 1 + 무작위 읽기 × 4 (PostgreSQL seq_page_cost : random_page_cost).
 *    전체 스캔 = 순차, 인덱스 페이지·인덱스를 통한 데이터 읽기 = 무작위
 * 7. 찾는 키: point = 가운데 행 (위치 floor(rows / 2)), range = 가운데를 중심으로 k행
 *    (시작 위치 floor((rows − k) / 2))
 * 8. 재생 프레임: 트리 내려가기는 1페이지 = 1프레임, 리프 스캔·데이터 읽기는 단계마다 최대 24프레임으로 묶는다
 *    (전체 프레임 ≤ 1 + 높이 + 48)
 */

/** 설정 형식 = openapi 스키마에서 생성된 타입 (손으로 만들지 않는다) */
export type DbIndexConfig = DbIndexConfigSchema;

/** 스키마 기본값 (docs/openapi/schemas/experiment-types/db_index.json, 테스트로 일치 확인) */
export const DEFAULT_CONFIG: DbIndexConfig = {
  rows: 100_000,
  index: "none",
  query: "point",
  selectivity: 0.01,
  fanout: 100,
  rows_per_page: 100,
};

/** 규칙 6 */
export const SEQ_PAGE_COST = 1;
export const RANDOM_PAGE_COST = 4;
/** 규칙 8 */
export const MAX_FRAMES_PER_PHASE = 24;

/** 페이지 번호 구간 [시작, 끝] (양 끝 포함) */
export type PageRange = [number, number];

export type Phase = "start" | "descend" | "leaf_scan" | "data";

/** 재생 한 장면: 여기까지 읽은 상태 */
export interface DbIndexFrame {
  t: number;
  phase: Phase;
  pages_read: number;
  seq_reads: number;
  random_reads: number;
  relative_time: number;
  /** 루트부터 지금까지 내려간 레벨별 노드 번호 (레벨마다 0부터) */
  path: number[];
  /** 읽은 리프 구간 (리프 레벨의 노드 번호). 아직 없으면 null */
  leaf_range: PageRange | null;
  /** 읽은 데이터 페이지 구간 (서로 다른 페이지) */
  visited_pages: PageRange[];
  /** 이 장면에서 처리한 결과 행 수 (range의 데이터 단계) */
  rows_fetched: number;
}

export interface DbIndexResult {
  /** 기본값을 채운 실제 설정 */
  config: DbIndexConfig;
  /** 데이터 페이지 수 P */
  data_pages: number;
  /** B+트리 높이 (index = none이면 0) */
  height: number;
  /** 레벨별 노드 수 (루트부터, index = none이면 빈 배열) */
  level_nodes: number[];
  /** 결과 행 수 (point = 1) */
  result_rows: number;
  /** 찾는 행 위치 구간 [시작, 끝] (0부터. id = 위치 + 1) */
  target: PageRange;
  pages_read: number;
  seq_reads: number;
  random_reads: number;
  relative_time: number;
  /** 루트→리프 경로 (index = none이면 빈 배열) */
  path: number[];
  leaf_range: PageRange | null;
  visited_pages: PageRange[];
  frames: DbIndexFrame[];
}

export class DbIndexConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DbIndexConfigError";
  }
}

/** 설정 일부만 줘도 동작하게 기본값을 채운다 (공통 규칙: 모든 필드는 기본값이 있다) */
export function withDefaults(config: Partial<DbIndexConfig> = {}): DbIndexConfig {
  return {
    rows: config.rows ?? DEFAULT_CONFIG.rows,
    index: config.index ?? DEFAULT_CONFIG.index,
    query: config.query ?? DEFAULT_CONFIG.query,
    selectivity: config.selectivity ?? DEFAULT_CONFIG.selectivity,
    fanout: config.fanout ?? DEFAULT_CONFIG.fanout,
    rows_per_page: config.rows_per_page ?? DEFAULT_CONFIG.rows_per_page,
  };
}

const isIntIn = (v: unknown, min: number, max: number) =>
  typeof v === "number" && Number.isInteger(v) && v >= min && v <= max;

/** 스키마 범위 검사. 콘텐츠 JSON이 그대로 들어와도 안전하게 */
export function validateConfig(config: DbIndexConfig): void {
  const { rows, index, query, selectivity, fanout, rows_per_page } = config;
  if (!isIntIn(rows, 1000, 1_000_000)) throw new DbIndexConfigError("rows는 1,000~1,000,000 정수");
  if (!["none", "btree"].includes(index)) {
    throw new DbIndexConfigError(`알 수 없는 인덱스: ${String(index)}`);
  }
  if (!["point", "range"].includes(query)) {
    throw new DbIndexConfigError(`알 수 없는 조회: ${String(query)}`);
  }
  if (typeof selectivity !== "number" || !(selectivity >= 0.0001 && selectivity <= 1)) {
    throw new DbIndexConfigError("selectivity는 0.0001~1");
  }
  if (!isIntIn(fanout, 4, 200)) throw new DbIndexConfigError("fanout은 4~200 정수");
  if (!isIntIn(rows_per_page, 10, 200)) {
    throw new DbIndexConfigError("rows_per_page는 10~200 정수");
  }
}

/** 레벨별 노드 수, 루트부터 (규칙 2) */
export function btreeLevels(rows: number, fanout: number): number[] {
  const levels = [Math.ceil(rows / fanout)];
  while (levels[0]! > 1) levels.unshift(Math.ceil(levels[0]! / fanout));
  return levels;
}

/** 결과 행 수 (규칙 5). 0.07 × 100 = 7.000…01 같은 부동소수 오차를 12자리에서 정리한다 */
export function resultRows(rows: number, selectivity: number): number {
  const exact = Number((rows * selectivity).toPrecision(12));
  return Math.min(rows, Math.max(1, Math.ceil(exact)));
}

/** 리프 위치 → 루트부터의 경로 */
function pathTo(leaf: number, height: number, fanout: number): number[] {
  const path = [leaf];
  for (let level = 1; level < height; level++) path.unshift(Math.floor(path[0]! / fanout));
  return path;
}

/** 0 … total을 최대 n개 구간으로 나눈 끝점 (마지막 = total) */
function chunkEnds(total: number, n: number): number[] {
  const count = Math.min(total, n);
  return Array.from({ length: count }, (_, i) => Math.round((total * (i + 1)) / count));
}

/** 설정을 받아 조회 한 번의 페이지 읽기를 계산한다 */
export function run(input: Partial<DbIndexConfig> = {}): DbIndexResult {
  const config = withDefaults(input);
  validateConfig(config);
  const { rows, index, query, selectivity, fanout, rows_per_page: rpp } = config;

  const dataPages = Math.ceil(rows / rpp);
  const k = query === "point" ? 1 : resultRows(rows, selectivity);
  const start = query === "point" ? Math.floor(rows / 2) : Math.floor((rows - k) / 2);
  const target: PageRange = [start, start + k - 1];
  const pageOf = (row: number) => Math.floor(row / rpp);

  const levelNodes = index === "btree" ? btreeLevels(rows, fanout) : [];
  const height = levelNodes.length;

  // 진행 상태 (프레임마다 복사)
  let seq = 0;
  let random = 0;
  const path: number[] = [];
  let leafRange: PageRange | null = null;
  let visited: PageRange[] = [];
  let fetched = 0;
  const frames: DbIndexFrame[] = [];
  const snap = (phase: Phase) =>
    frames.push({
      t: frames.length,
      phase,
      pages_read: seq + random,
      seq_reads: seq,
      random_reads: random,
      relative_time: seq * SEQ_PAGE_COST + random * RANDOM_PAGE_COST,
      path: [...path],
      leaf_range: leafRange && [...leafRange],
      visited_pages: visited.map((r) => [...r]),
      rows_fetched: fetched,
    });
  snap("start");

  if (index === "none") {
    // 규칙 3: 전체 스캔 (순차)
    for (const end of chunkEnds(dataPages, MAX_FRAMES_PER_PHASE)) {
      seq = end;
      visited = [[0, end - 1]];
      snap("data");
    }
  } else {
    // 규칙 4·5: 루트 → 첫 리프
    const firstLeaf = Math.floor(target[0] / fanout);
    const fullPath = pathTo(firstLeaf, height, fanout);
    for (const node of fullPath) {
      path.push(node);
      random += 1;
      if (path.length === height) leafRange = [firstLeaf, firstLeaf];
      snap("descend");
    }
    // 이어지는 리프 (range가 여러 리프에 걸칠 때)
    const lastLeaf = Math.floor(target[1] / fanout);
    const extraLeaves = lastLeaf - firstLeaf;
    if (extraLeaves > 0) {
      const base = random;
      for (const end of chunkEnds(extraLeaves, MAX_FRAMES_PER_PHASE)) {
        random = base + end;
        leafRange = [firstLeaf, firstLeaf + end];
        snap("leaf_scan");
      }
    }
    // 결과 행마다 데이터 페이지 1번 (무작위)
    const base = random;
    for (const end of chunkEnds(k, MAX_FRAMES_PER_PHASE)) {
      random = base + end;
      fetched = end;
      visited = [[pageOf(target[0]), pageOf(target[0] + end - 1)]];
      snap("data");
    }
  }

  const last = frames.at(-1)!;
  return {
    config,
    data_pages: dataPages,
    height,
    level_nodes: levelNodes,
    result_rows: k,
    target,
    pages_read: last.pages_read,
    seq_reads: last.seq_reads,
    random_reads: last.random_reads,
    relative_time: last.relative_time,
    path: last.path,
    leaf_range: last.leaf_range,
    visited_pages: last.visited_pages,
    frames,
  };
}
