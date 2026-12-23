import { formatMs, REQUEST_LABELS, TOTAL_TIME_LABEL } from "./url_journey/ui/urlJourneyHelpers";

export interface MetricBox {
  key: string;
  label: string;
  value: string;
}

const METRICS: ReadonlyArray<{ key: string; label: string; format: (v: number) => string }> = [
  { key: "pages_read", label: "읽은 페이지", format: (v) => `${v.toLocaleString("ko-KR")}쪽` },
  { key: "relative_time", label: "상대 소요 시간", format: (v) => v.toLocaleString("ko-KR") },
  { key: "collisions", label: "충돌", format: (v) => `${v}회` },
  { key: "avg_probe", label: "평균 탐색 길이", format: (v) => v.toFixed(2) },
  { key: "rehashes", label: "리해시", format: (v) => `${v}회` },
  { key: "total_ms", label: TOTAL_TIME_LABEL, format: formatMs },
  { key: "request_1_ms", label: REQUEST_LABELS[1], format: formatMs },
  { key: "request_2_ms", label: REQUEST_LABELS[2], format: formatMs },
];

/**
 * url_journey·db_index·hash_table의 엔진 결과 지표를 화면 상자로 바꾼다. 없는 지표는 건너뛴다.
 * cpu_scheduler 지표는 각 화면이 따로 그린다.
 */
export function simulatorMetricBoxes(metrics: Record<string, unknown> | null): MetricBox[] {
  if (!metrics) return [];
  return METRICS.flatMap(({ key, label, format }) => {
    const value = metrics[key];
    return typeof value === "number" && Number.isFinite(value)
      ? [{ key, label, value: format(value) }]
      : [];
  });
}
