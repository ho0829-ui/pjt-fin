import type { DbIndexConfig, DbIndexResult, PageRange } from "../engine";

export const ROWS_RANGE = { min: 1_000, max: 1_000_000 } as const;
export const SELECTIVITY_RANGE = { min: 0.0001, max: 1 } as const;
/** 로그 슬라이더의 눈금 수 (0 … LOG_STEPS) */
export const LOG_STEPS = 100;
/** 데이터 페이지 띠의 최대 칸 수 */
export const MAX_PAGE_CELLS = 200;
/** 트리 한 층에 그리는 최대 노드 칸 수 */
export const MAX_NODE_CELLS = 24;

/** 슬라이더 위치(0 … LOG_STEPS) → 값. 유효숫자 2자리로 정리하고 양 끝은 정확히 맞춘다 */
export function logSliderToValue(position: number, min: number, max: number): number {
  if (position <= 0) return min;
  if (position >= LOG_STEPS) return max;
  const raw = min * (max / min) ** (position / LOG_STEPS);
  return Math.min(max, Math.max(min, Number(raw.toPrecision(2))));
}

/** 값 → 슬라이더 위치 (범위 밖이면 양 끝) */
export function valueToLogSlider(value: number, min: number, max: number): number {
  if (!(value > min)) return 0;
  if (value >= max) return LOG_STEPS;
  return Math.round((Math.log(value / min) / Math.log(max / min)) * LOG_STEPS);
}

/** total개를 최대 maxCells칸으로 묶는다. 칸마다 담은 구간 [시작, 끝] (양 끝 포함) */
export function groupCells(total: number, maxCells: number): PageRange[] {
  const count = Math.min(total, maxCells);
  return Array.from({ length: count }, (_, i) => [
    Math.floor((i * total) / count),
    Math.floor(((i + 1) * total) / count) - 1,
  ]);
}

export function overlaps(cell: PageRange, ranges: readonly PageRange[]): boolean {
  return ranges.some(([start, end]) => cell[0] <= end && cell[1] >= start);
}

/** 찾는 행이 들어 있는 데이터 페이지 구간 */
export function targetPages(result: DbIndexResult): PageRange {
  const { rows_per_page: rpp } = result.config;
  return [Math.floor(result.target[0] / rpp), Math.floor(result.target[1] / rpp)];
}

const FIELD_LABELS: ReadonlyArray<[keyof DbIndexConfig, string]> = [
  ["rows_per_page", "페이지당 행 수"],
  ["rows", "행 수"],
  ["selectivity", "선택도"],
  ["fanout", "노드당 키 수"],
];

/** 엔진 오류 문구의 필드 이름을 화면 이름으로 바꾼다 */
export function friendlyConfigError(message: string): string {
  for (const [field, label] of FIELD_LABELS) {
    if (message.startsWith(field)) {
      const rest = message.slice(field.length).replace(/^[은는]/, "");
      return `${label}: ${rest.trim()} 범위로 입력해 주세요.`;
    }
  }
  return message;
}

const num = (value: number) => value.toLocaleString("ko-KR");

/** 지금 장면 한 줄 설명 (화면 문구와 aria-live에 함께 쓴다) */
export function describeFrame(result: DbIndexResult, tick: number): string {
  const frame = result.frames[Math.min(tick, result.frames.length - 1)]!;
  const done = tick >= result.frames.length - 1;
  const suffix = done ? ` 조회 완료, 상대 시간 ${num(frame.relative_time)}.` : "";
  switch (frame.phase) {
    case "start":
      return "실행을 누르면 조회를 시작해요.";
    case "descend":
      return `트리 ${frame.path.length}층(전체 ${result.height}층)의 노드 #${num(frame.path.at(-1)! + 1)}을 읽었어요.`;
    case "leaf_scan": {
      const [start, end] = frame.leaf_range!;
      return `옆으로 이어진 리프 ${num(end - start + 1)}개를 읽었어요.`;
    }
    case "data":
      return result.config.index === "none"
        ? `사서가 데이터 페이지 ${num(frame.pages_read)} / ${num(result.data_pages)}쪽을 차례로 훑었어요.${suffix}`
        : `찾은 행 ${num(frame.rows_fetched)} / ${num(result.result_rows)}개의 데이터 페이지를 읽었어요.${suffix}`;
  }
}
