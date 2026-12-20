import { describe, expect, it, vi } from "vitest";

import { FLAGSHIP_SCALE, layoutBenches, MAX_BENCH_SLOTS, MIN_BENCH_DISTANCE } from "./layout";

function minPairwiseDistance(points: Array<{ x: number; z: number }>): number {
  let min = Number.POSITIVE_INFINITY;
  for (let i = 0; i < points.length; i += 1) {
    for (let j = i + 1; j < points.length; j += 1) {
      const a = points[i]!;
      const b = points[j]!;
      const dist = Math.hypot(a.x - b.x, a.z - b.z);
      if (dist < min) min = dist;
    }
  }
  return min;
}

describe("layoutBenches", () => {
  it("개수 1·5·12에서 대표 실험대를 정면 중앙 1.3배로 배치하고 모든 실험대가 겹치지 않는다", () => {
    for (const count of [1, 5, 12]) {
      const flagshipIndex = Math.min(1, count - 1);
      const placements = layoutBenches(count, flagshipIndex);
      expect(placements).toHaveLength(count);

      const flagship = placements[flagshipIndex]!;
      expect(flagship.isFlagship).toBe(true);
      expect(flagship.x).toBe(0);
      expect(flagship.scale).toBe(FLAGSHIP_SCALE);

      for (let i = 0; i < placements.length; i += 1) {
        if (i === flagshipIndex) continue;
        expect(placements[i]!.isFlagship).toBe(false);
        expect(placements[i]!.scale).toBe(1);
      }

      if (count > 1) {
        expect(minPairwiseDistance(placements)).toBeGreaterThanOrEqual(MIN_BENCH_DISTANCE);
      }
    }
  });

  it("13개 이상이면 경고를 남기고 12개까지만 배치한다", () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      const placements = layoutBenches(15, 0);
      expect(placements).toHaveLength(MAX_BENCH_SLOTS);
      expect(warnSpy).toHaveBeenCalledTimes(1);
      expect(minPairwiseDistance(placements)).toBeGreaterThanOrEqual(MIN_BENCH_DISTANCE);
    } finally {
      warnSpy.mockRestore();
    }
  });

  it("0개 이하이면 빈 배열을 돌려주고, 대표 실험대가 없어도 12개까지 겹치지 않는다", () => {
    expect(layoutBenches(0, 0)).toEqual([]);
    expect(layoutBenches(-3, 0)).toEqual([]);

    const noFlagship = layoutBenches(12, -1);
    expect(noFlagship).toHaveLength(12);
    expect(noFlagship.every((p) => !p.isFlagship && p.scale === 1)).toBe(true);
    expect(minPairwiseDistance(noFlagship)).toBeGreaterThanOrEqual(MIN_BENCH_DISTANCE);
  });
});
