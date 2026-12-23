export const UNKNOWN = "알 수 없음";

/** 서버의 p95 구간 가운데 가장 큰 값. 이 값은 "5초를 넘었다"까지만 알려 준다. */
const LAST_BUCKET_MS = 10_000;

function orUnknown(value: number | null, format: (value: number) => string): string {
  return value === null ? UNKNOWN : format(value);
}

export function formatCount(value: number | null, unit = ""): string {
  return orUnknown(value, (n) => `${n.toLocaleString("ko-KR")}${unit}`);
}

export function formatRps(value: number | null): string {
  return orUnknown(value, (n) => (n >= 100 ? Math.round(n).toLocaleString("ko-KR") : String(n)));
}

/** p95는 구간의 위쪽 끝값이라 "이하"로 읽는다. */
export function formatP95(value: number | null): string {
  return orUnknown(value, (ms) => {
    if (ms >= LAST_BUCKET_MS) return "5초 넘음";
    return ms >= 1000 ? `${ms / 1000}초 이하` : `${ms}ms 이하`;
  });
}

/** 0이나 100%에 가깝기만 한 값을 딱 0%·100%로 보이지 않게 한다. */
export function formatPercent(value: number | null): string {
  return orUnknown(value, (ratio) => {
    if (ratio > 0 && ratio < 0.001) return "0.1% 미만";
    const percent = Math.round(ratio * 1000) / 10;
    return `${ratio < 1 ? Math.min(percent, 99.9) : percent}%`;
  });
}

export function formatDuration(ms: number): string {
  return ms < 10 ? `${ms.toFixed(1)}ms` : `${Math.round(ms).toLocaleString("ko-KR")}ms`;
}
