import { describe, expect, it } from "vitest";

import { createCampusCrowd } from "./campusCrowd";
import { CAMPUS_BENCHES, CAMPUS_TRACK, SKATE_PARK } from "./campusPaths";
import { createCampusPedestrians } from "./campusPedestrians";
import { createCampusTraffic } from "./campusTraffic";

function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

describe("campusCrowd", () => {
  it("러너는 트랙 위에서만 돌고 서로 부딪히지 않는다", () => {
    const crowd = createCampusCrowd(seeded(2));
    const runners = crowd.poses.filter(({ posture }) => posture === "run");
    const { x: cx, z: cz, half } = CAMPUS_TRACK;
    let closest = Infinity;
    for (let frame = 0; frame < 3000; frame += 1) {
      crowd.step(0.05);
      for (const [i, { x, z }] of runners.entries()) {
        const radius = Math.hypot(x - cx, Math.max(0, Math.abs(z - cz) - half));
        if (radius < 15.6 || radius > 19.4) throw new Error(`트랙 밖: ${x}, ${z}`);
        for (const other of runners.slice(i + 1)) {
          closest = Math.min(closest, Math.hypot(other.x - x, other.z - z));
        }
      }
    }
    expect(runners.length).toBeGreaterThanOrEqual(10);
    expect(closest).toBeGreaterThan(1);
  });

  it("벤치마다 쉬는 사람이 있고 자리를 떠나지 않는다", () => {
    const crowd = createCampusCrowd(seeded(4));
    const seated = crowd.poses.filter(({ posture }) => posture === "bench");
    const before = seated.map(({ x, z }) => [x, z]);
    for (let frame = 0; frame < 200; frame += 1) crowd.step(0.05);
    expect(seated.map(({ x, z }) => [x, z])).toEqual(before);
    for (const [x, z] of CAMPUS_BENCHES) {
      expect(seated.some((pose) => Math.hypot(pose.x - x, pose.z - z) < 1)).toBe(true);
    }
  });

  it("보드장에서는 양 끝 경사면을 타고 올라갔다 내려온다", () => {
    const { north, south, ramp, height } = SKATE_PARK;
    const crowd = createCampusCrowd(seeded(5));
    const inPark = crowd.riders.filter(({ x, posture }) => posture === "board" && x < -103);
    expect(inPark.length).toBeGreaterThanOrEqual(8);
    const highest = inPark.map(() => 0);
    const lowest = inPark.map(() => Infinity);
    for (let frame = 0; frame < 1500; frame += 1) {
      crowd.step(0.05);
      inPark.forEach(({ z, ground }, i) => {
        if (z < north - ramp || z > south + ramp) throw new Error(`보드장 밖: ${z}`);
        highest[i] = Math.max(highest[i]!, ground);
        lowest[i] = Math.min(lowest[i]!, ground);
      });
    }
    for (const top of highest) {
      expect(top).toBeGreaterThan(1.2);
      expect(top).toBeLessThan(0.44 + height);
    }
    for (const low of lowest) expect(low).toBeCloseTo(0.44, 1);
  });

  it.each([3, 8, 21])(
    "자전거와 보드가 보행자를 치지 않고 계속 달린다 (시드 %i)",
    (seed) => {
      const random = seeded(seed);
      const traffic = createCampusTraffic([], random);
      const walkers = createCampusPedestrians(170, traffic, random);
      const crowd = createCampusCrowd(random);
      const { riders } = crowd;
      const others = crowd.poses.filter((pose) => !riders.includes(pose));
      // 자전거끼리는 한 번씩만 견준다.
      const people = [...riders, ...walkers.poses];
      // 가만히 있는 사람은 길에서 넉넉히 떨어져 있어야 한다.
      let nearest = Infinity;
      const started = riders.map(({ stride }) => stride);
      const hits: string[] = [];
      for (let frame = 0; frame < 4000; frame += 1) {
        traffic.step(0.05);
        walkers.step(0.05, riders);
        crowd.step(0.05, walkers.poses);
        for (const [i, rider] of riders.entries()) {
          for (const other of others) {
            if (other.posture === "run") continue;
            nearest = Math.min(nearest, Math.hypot(other.x - rider.x, other.z - rider.z));
          }
          for (const [k, other] of people.entries()) {
            if (k <= i) continue;
            if (Math.abs(other.x - rider.x) + Math.abs(other.z - rider.z) > 1) continue;
            // 처음 놓인 자리가 우연히 겹친 경우는 비켜 갈 시간을 준다.
            if (frame > 100 && Math.hypot(other.x - rider.x, other.z - rider.z) < 0.6) {
              hits.push(`${frame}: ${rider.x.toFixed(1)}, ${rider.z.toFixed(1)}`);
            }
          }
        }
      }
      expect(hits).toEqual([]);
      expect(nearest).toBeGreaterThan(1.5);
      for (const [i, { stride }] of riders.entries()) {
        expect(stride - started[i]!).toBeGreaterThan(150);
      }
    },
    20_000,
  );
});
