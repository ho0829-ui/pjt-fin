import { formatMs, REQUEST_LABELS, TOTAL_TIME_LABEL } from "./urlJourneyHelpers";

/** S13 ④·S14가 보여 주는 지표 카드 하나 */
export interface MetricBox {
  key: string;
  label: string;
  value: string;
}

const METRICS = [
  { key: "total_ms", label: TOTAL_TIME_LABEL },
  { key: "request_1_ms", label: REQUEST_LABELS[1] },
  { key: "request_2_ms", label: REQUEST_LABELS[2] },
] as const;

/**
 * 시뮬레이터가 넘긴 지표(엔진 결과 그대로)를 카드로 만든다. 이름은 시뮬레이터 화면과 같다.
 * url_journey 지표가 없으면(다른 시뮬레이터·새로고침) 빈 배열이다.
 */
export function urlJourneyMetricBoxes(
  metrics: Record<string, number | string | undefined> | null,
): MetricBox[] {
  return METRICS.flatMap(({ key, label }) => {
    const value = metrics?.[key];
    return typeof value === "number" && Number.isFinite(value)
      ? [{ key, label, value: formatMs(value) }]
      : [];
  });
}
