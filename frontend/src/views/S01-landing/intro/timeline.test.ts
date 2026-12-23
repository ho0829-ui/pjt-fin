import { describe, expect, it } from "vitest";

import { arrivalTime, INTRO, REVEAL, revealRadius, sampleTrack } from "./timeline";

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

  it("도시가 마지막에 몰아서 완성되지 않고, 로고가 모이기 전에 다 지어진다", () => {
    // 시각마다 새로 짓기 시작하는 땅의 넓이. 어느 1초에도 전체의 5분의 2를 넘지 않는다.
    const covered = (t: number) => Math.min(1, (revealRadius(t) / REVEAL.radius) ** 2);
    for (let t = 0; t <= INTRO.end; t += 0.1) {
      expect(covered(t + 1) - covered(t)).toBeLessThan(0.4);
    }
    // 가장 먼 건물이 가장 높아도(어긋남 0.8초 + 2.92초) 로고가 다 모이기 전에 끝난다.
    expect(arrivalTime(REVEAL.radius) + 0.8 + 2.92).toBeLessThan(INTRO.assembled);
  });

  it("파문이 닿는 시각은 퍼진 거리를 거꾸로 푼 값이다", () => {
    for (const distance of [5, 60, 200, 460, 600]) {
      expect(revealRadius(arrivalTime(distance))).toBeCloseTo(distance, 6);
    }
  });
});
