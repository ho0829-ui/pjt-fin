import { describe, expect, it } from "vitest";

import { INTRO, revealRadius, sampleTrack } from "./timeline";

describe("인트로 시간표", () => {
  it("열쇠 시각에서는 정해 둔 값을 그대로 지나고 양 끝 밖에서는 멈춘다", () => {
    const keys = [
      [0, 1, 10],
      [1, 3, 20],
      [4, 9, 0],
    ] as const;
    expect(sampleTrack(keys, -1)).toEqual([1, 10]);
    expect(sampleTrack(keys, 1)).toEqual([3, 20]);
    expect(sampleTrack(keys, 9)).toEqual([9, 0]);
  });

  it("파문은 블록이 닿은 뒤에만 퍼지고 줄어들지 않는다", () => {
    expect(revealRadius(INTRO.impact)).toBe(0);
    let previous = 0;
    for (let t = INTRO.impact; t <= INTRO.end; t += 0.1) {
      const radius = revealRadius(t);
      expect(radius).toBeGreaterThanOrEqual(previous);
      previous = radius;
    }
    // 도시 끝까지 닿아야 마지막 장면에 빈 곳이 없다.
    expect(previous).toBeGreaterThan(600);
  });
});
