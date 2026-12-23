import { describe, expect, it } from "vitest";

import { UNKNOWN, formatCount, formatP95, formatPercent } from "./metricFormat";
import { addCacheState, lineSegments, niceMax, type OffSpan } from "./metricHistory";
import { median } from "./probe";

describe("지표 표기", () => {
  it("null은 0이 아니라 알 수 없음이다", () => {
    expect(formatCount(null, "대")).toBe(UNKNOWN);
    expect(formatCount(0, "대")).toBe("0대");
    expect(formatPercent(null)).toBe(UNKNOWN);
    expect(formatP95(null)).toBe(UNKNOWN);
  });

  it("p95는 구간의 끝값이라 이하로, 마지막 구간은 넘음으로 읽는다", () => {
    expect(formatP95(25)).toBe("25ms 이하");
    expect(formatP95(2000)).toBe("2초 이하");
    expect(formatP95(10000)).toBe("5초 넘음");
  });

  it("거의 0%·100%인 값을 딱 떨어진 값으로 보이지 않는다", () => {
    expect(formatPercent(0.0004)).toBe("0.1% 미만");
    expect(formatPercent(0.9999)).toBe("99.9%");
    expect(formatPercent(1)).toBe("100%");
    expect(formatPercent(0)).toBe("0%");
  });
});

describe("캐시를 끈 구간", () => {
  const off: readonly OffSpan[] = addCacheState([], { at: 100, enabled: false, until: 400 });

  it("같은 끄기를 다시 읽으면 늘어나지 않고, 일찍 켜면 그때 끝난다", () => {
    expect(addCacheState(off, { at: 200, enabled: false, until: 401 })).toEqual([
      { from: 100, to: 401 },
    ]);
    expect(addCacheState(off, { at: 250, enabled: true, until: null })).toEqual([
      { from: 100, to: 250 },
    ]);
  });

  it("끝난 뒤 다시 끄면 새 구간이고, 모르는 상태는 구간을 바꾸지 않는다", () => {
    expect(addCacheState(off, { at: 500, enabled: false, until: 900 })).toHaveLength(2);
    expect(addCacheState(off, { at: 500, enabled: true, until: null })).toEqual(off);
    expect(addCacheState(off, { at: 200, enabled: null, until: null })).toBe(off);
  });
});

describe("그래프 계산", () => {
  it("값이 없거나 오래 빈 곳에서 선을 끊는다", () => {
    const at = (t: number, value: number | null) => ({ t, value });
    const segments = lineSegments([
      at(0, 1),
      at(5_000, 2),
      at(10_000, null),
      at(15_000, 3),
      at(60_000, 4),
    ]);
    expect(segments.map((segment) => segment.map((point) => point.value))).toEqual([
      [1, 2],
      [3],
      [4],
    ]);
  });

  it("세로축 끝은 1·2·5의 배수로 올린다", () => {
    expect(niceMax([12, null], 1)).toBe(20);
    expect(niceMax([300], 50)).toBe(500);
    expect(niceMax([], 50)).toBe(50);
  });

  it("중앙값", () => {
    expect(median([])).toBeNull();
    expect(median([9, 1, 5])).toBe(5);
    expect(median([1, 3, 9, 5])).toBe(4);
  });
});
