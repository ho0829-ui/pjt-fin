import { describe, expect, it, vi } from "vitest";

import {
  assignModelNodes,
  layoutBenches,
  MAX_BENCH_SLOTS,
  MIN_BENCH_DISTANCE,
  MODEL_BENCH_NODES,
  MODEL_CAMERA,
  MODEL_FLAGSHIP_NODE,
  modelCameraFov,
} from "./layout";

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
      expect(flagship.scale).toBe(1.3);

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

describe("assignModelNodes", () => {
  const benches = (n: number, flagship = 0) =>
    Array.from({ length: n }, (_, i) => ({ slug: `e${i}`, is_flagship: i === flagship }));

  it("대표는 콘솔, 나머지는 목록 순서대로 연구원 3명과 방 안의 물체가 맡는다", () => {
    const result = assignModelNodes(benches(6, 1)).map((r) => [r.bench.slug, r.node]);
    expect(result).toEqual([
      ["e1", MODEL_FLAGSHIP_NODE],
      ["e0", "Researcher1"],
      ["e2", "Researcher2"],
      ["e3", "Researcher3"],
      ["e4", "Whiteboard"],
      ["e5", "Terminal"],
    ]);
  });

  it("대표가 없으면 콘솔을 비우고, 물체보다 많은 실험은 빼며, 0개면 비어 있다", () => {
    const result = assignModelNodes(benches(12, -1));
    expect(result.map((r) => r.node)).toEqual([...MODEL_BENCH_NODES]);
    expect(assignModelNodes([])).toEqual([]);
  });
});

describe("modelCameraFov", () => {
  it("좁은 화면에서는 세로 화각을 넓혀 가로 범위를 유지한다", () => {
    const horizontal = (aspect: number) =>
      2 * Math.atan(Math.tan((modelCameraFov(aspect) * Math.PI) / 360) * aspect);
    expect(horizontal(1)).toBeCloseTo(horizontal(MODEL_CAMERA.referenceAspect), 5);
    expect(modelCameraFov(3)).toBeCloseTo(modelCameraFov(MODEL_CAMERA.referenceAspect), 5);
  });
});
