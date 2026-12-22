import type { ControlRoomMetrics } from "@/api/controlRoom";

/** 그래프에 남기는 길이 */
export const HISTORY_MS = 5 * 60_000;
/** 이보다 오래 비면(탭을 숨겼거나 연결이 끊김) 선을 잇지 않는다. */
const MAX_GAP_MS = 20_000;
/** 점이 하나일 때 쓰는 가로 폭 */
const MIN_SPAN_MS = 5_000;

/** 시각은 모두 서버 시계(ms)다. */
export interface HistoryPoint {
  t: number;
  p95: number | null;
  rps: number | null;
  hitRate: number | null;
}

/** 캐시를 끈 구간. `to`가 null이면 언제 켜질지 모른다. */
export interface OffSpan {
  from: number;
  to: number | null;
}

export interface CacheSnapshot {
  /** 서버가 이 상태를 본 시각 */
  at: number;
  /** null이면 서버도 모른다. */
  enabled: boolean | null;
  until: number | null;
}

export interface ChartPoint {
  t: number;
  value: number | null;
}

export type Domain = readonly [from: number, to: number];

export function toMs(iso: string | null): number | null {
  if (iso === null) return null;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? null : ms;
}

/** 서버는 5초 동안 같은 사본을 준다. 같은 시각의 값은 다시 넣지 않는다. */
export function addPoint(
  points: readonly HistoryPoint[],
  metrics: ControlRoomMetrics,
): readonly HistoryPoint[] {
  const t = toMs(metrics.generated_at);
  const last = points[points.length - 1];
  if (t === null || (last && t <= last.t)) return points;
  const next = {
    t,
    p95: metrics.traffic.p95_ms,
    rps: metrics.traffic.rps,
    hitRate: metrics.cache.hit_rate,
  };
  return [...points.filter((point) => point.t >= t - HISTORY_MS), next];
}

/** 새로 본 캐시 상태를 끈 구간 목록에 반영한다. */
export function addCacheState(spans: readonly OffSpan[], state: CacheSnapshot): readonly OffSpan[] {
  if (state.enabled === null) return spans;
  const last = spans[spans.length - 1];
  const open = last !== undefined && (last.to === null || last.to > state.at);
  if (state.enabled) {
    return open ? [...spans.slice(0, -1), { from: last.from, to: state.at }] : spans;
  }
  return open
    ? [...spans.slice(0, -1), { from: last.from, to: state.until }]
    : [...spans, { from: state.at, to: state.until }];
}

/** 처음부터 가로를 다 채우고, 5분이 지나면 옛 점부터 밀어낸다. */
export function timeDomain(points: readonly { t: number }[]): Domain {
  const first = points[0]?.t ?? 0;
  const last = points[points.length - 1]?.t ?? 0;
  return [Math.min(first, last - MIN_SPAN_MS), last];
}

export function timeRatio(t: number, [from, to]: Domain): number {
  return Math.min(1, Math.max(0, (t - from) / (to - from)));
}

/** 값이 없거나 오래 빈 곳에서 끊은 선 조각들 */
export function lineSegments(
  points: readonly ChartPoint[],
): readonly (readonly { t: number; value: number }[])[] {
  const segments: { t: number; value: number }[][] = [];
  let previous: number | null = null;
  for (const { t, value } of points) {
    if (value === null) {
      previous = null;
      continue;
    }
    if (previous === null || t - previous > MAX_GAP_MS) segments.push([]);
    segments[segments.length - 1]!.push({ t, value });
    previous = t;
  }
  return segments;
}

/** 세로축의 위쪽 끝. 1·2·5의 배수로 올린다. */
export function niceMax(values: readonly (number | null)[], minimum: number): number {
  const top = Math.max(minimum, ...values.map((value) => value ?? 0));
  const unit = 10 ** Math.floor(Math.log10(top));
  const step = [1, 2, 5, 10].find((candidate) => top <= candidate * unit) ?? 10;
  return step * unit;
}
