import { describe, expect, it } from "vitest";

import { CAMPUS_ROAD_GRID } from "./campusLayout";
import { buildWalkways, createCampusPedestrians } from "./campusPedestrians";
import { createCampusTraffic } from "./campusTraffic";

function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

const FLEET = Array.from({ length: 44 }, (_, i) => [0, i % 9 === 0 ? 9.8 : 4.4] as const);

describe("campusPedestrians", () => {
  it("인도와 횡단보도가 모두 이어져 있어 어디서든 맵 밖으로 나갈 수 있다", () => {
    const nodes = buildWalkways(createCampusTraffic([]).signals);
    const reached = new Set([0]);
    const queue = [0];
    while (queue.length > 0) {
      for (const { to } of nodes[queue.pop()!]!.edges) {
        if (!reached.has(to)) {
          reached.add(to);
          queue.push(to);
        }
      }
    }
    expect(reached.size).toBe(nodes.length);
    expect(nodes.filter((node) => node.exit).length).toBeGreaterThan(20);
  });

  it("보행 신호에만 차도로 내려가고 차와 부딪히지 않는다", () => {
    const random = seeded(11);
    const traffic = createCampusTraffic(FLEET, random);
    const people = createCampusPedestrians(170, traffic, random);
    const { xs, zs } = CAMPUS_ROAD_GRID;
    const straightRoad = (x: number, z: number) =>
      xs.some((center) => Math.abs(x - center) < 3.9) ||
      [zs.north, zs.south].some((center) => Math.abs(z - center) < 3.9);
    let crossed = 0;
    let waited = 0;
    const hits: string[] = [];
    for (let frame = 0; frame < 8000; frame += 1) {
      traffic.step(0.05);
      people.step(0.05);
      for (const { x, z, walking } of people.poses) {
        if (!walking) waited += 1;
        if (!straightRoad(x, z)) continue;
        crossed += 1;
        for (const [i, car] of traffic.poses.entries()) {
          const [ox, oz] = [x - car.x, z - car.z];
          const along = Math.abs(ox * car.dx + oz * car.dz);
          const side = Math.abs(ox * car.dz - oz * car.dx);
          if (along < FLEET[i]![1] / 2 + 0.3 && side < 1.3) {
            hits.push(`${x.toFixed(1)}, ${z.toFixed(1)}`);
          }
        }
      }
    }
    expect(hits).toEqual([]);
    expect(crossed).toBeGreaterThan(200);
    expect(waited).toBeGreaterThan(200);
  });

  it("사람 대부분이 캠퍼스 블록 안에 머문다", () => {
    const random = seeded(5);
    const traffic = createCampusTraffic([], random);
    const people = createCampusPedestrians(170, traffic, random);
    const counts: number[] = [];
    for (let frame = 0; frame < 6000; frame += 1) {
      traffic.step(0.05);
      people.step(0.05);
      if (frame % 1000 !== 999) continue;
      counts.push(
        people.poses.filter(
          ({ x, z, scale }) => scale > 0 && x > -91 && x < 74 && z > -106.5 && z < 77.5,
        ).length,
      );
    }
    expect(Math.min(...counts)).toBeGreaterThan(95);
    // 길이 0인 구간을 밟으면 좌표가 사라진다.
    expect(people.poses.every(({ x, z, dx, dz }) => Number.isFinite(x + z + dx + dz))).toBe(true);
  });
});
