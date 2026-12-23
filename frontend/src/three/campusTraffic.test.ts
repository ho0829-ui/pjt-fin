import { describe, expect, it } from "vitest";

import { CAMPUS_ROAD_GRID } from "./campusLayout";
import { type Axis, type CarPose, createCampusTraffic, SIGNAL_CYCLE } from "./campusTraffic";

function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

type Polygon = ReadonlyArray<readonly [number, number]>;

/** 도로 가까이 선 두 건물의 바닥 [x, z] (campus.py) */
const NETWORK_LAB: Polygon = [
  [49.8, -32.5],
  [68.1, -52.5],
  [31.2, -93.4],
  [13.2, -74.1],
  [26.9, -59.2],
  [29.2, -61.6],
  [39.8, -50.5],
  [36.8, -46.6],
];
const CONTROL_CENTER: Polygon = [
  [0, 0],
  [18, -20.4],
  [0, -39.9],
  [-18, -19.5],
];

function inside([x, z]: readonly [number, number], polygon: Polygon): boolean {
  let hit = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const [ax, az] = polygon[i]!;
    const [bx, bz] = polygon[j]!;
    if (az > z !== bz > z && x < ((bx - ax) * (z - az)) / (bz - az) + ax) hit = !hit;
  }
  return hit;
}

function onRoad(x: number, z: number): boolean {
  const { xs, zs } = CAMPUS_ROAD_GRID;
  if (xs.some((center) => Math.abs(x - center) <= 4)) return true;
  if (Object.values(zs).some((center) => Math.abs(z - center) <= 4)) return true;
  // 교차로 모서리와 관제실 뒤 V자 길
  const nearCorner = xs.some(
    (cx) => Math.abs(x - cx) < 8 && Object.values(zs).some((cz) => Math.abs(z - cz) < 8),
  );
  return nearCorner || (z < -21.5 && z > -62 && x > -40 && x < 42);
}

/** 승용차에 버스와 트럭이 섞인 실제와 비슷한 구성 */
const FLEET = Array.from(
  { length: 44 },
  (_, i) => [0, i % 11 === 0 ? 9.5 : i % 7 === 0 ? 7 : 4] as const,
);

function cornersOf({ x, z, dx, dz }: CarPose, length: number, width = 1.8) {
  return (
    [
      [1, 1],
      [1, -1],
      [-1, -1],
      [-1, 1],
    ] as const
  ).map(([a, b]) => {
    const along = (a * length) / 2;
    const side = (b * width) / 2;
    return [x + dx * along - dz * side, z + dz * along + dx * side] as const;
  });
}

/** 두 차체(기울어진 사각형)가 겹치는지 */
function collide(a: CarPose, la: number, b: CarPose, lb: number): boolean {
  if (Math.hypot(a.x - b.x, a.z - b.z) > (la + lb) / 2 + 2) return false;
  const [pa, pb] = [cornersOf(a, la), cornersOf(b, lb)];
  return [a, b].every(({ dx, dz }) =>
    [
      [dx, dz],
      [-dz, dx],
    ].every(([ux, uz]) => {
      const project = (points: typeof pa) => points.map(([x, z]) => x * ux! + z * uz!);
      const [qa, qb] = [project(pa), project(pb)];
      return Math.min(...qa) < Math.max(...qb) && Math.min(...qb) < Math.max(...qa);
    }),
  );
}

describe("campusTraffic", () => {
  it.each([1, 7, 42])("차가 도로를 벗어나거나 건물·다른 차를 뚫지 않는다 (시드 %i)", (seed) => {
    const traffic = createCampusTraffic(FLEET, seeded(seed));
    let usedBend = false;
    let overlaps = 0;
    // 표본이 많아 단언을 매번 부르지 않고 어긴 자리만 모은다.
    const offRoad: string[] = [];
    const inBuilding: string[] = [];
    for (let frame = 0; frame < 6000; frame += 1) {
      traffic.step(0.05);
      if (frame % 5 !== 0) continue;
      const { city } = CAMPUS_ROAD_GRID;
      const visible = traffic.poses.filter(
        ({ x, z }) =>
          x > city.minX + 12 && x < city.maxX - 12 && z > city.minZ + 12 && z < city.maxZ - 12,
      );
      for (const { x, z } of visible) {
        if (!onRoad(x, z)) offRoad.push(`${x.toFixed(1)}, ${z.toFixed(1)}`);
        if (z < -40 && z > -75 && Math.abs(x) < 30) usedBend = true;
      }
      for (const [i, pose] of traffic.poses.entries()) {
        for (const corner of cornersOf(pose, FLEET[i]![1])) {
          if (inside(corner, NETWORK_LAB) || inside(corner, CONTROL_CENTER)) {
            inBuilding.push(corner.map((value) => value.toFixed(1)).join(", "));
          }
        }
        if (!visible.includes(pose)) continue;
        for (let j = i + 1; j < traffic.poses.length; j += 1) {
          const other = traffic.poses[j]!;
          if (!visible.includes(other)) continue;
          if (collide(pose, FLEET[i]![1], other, FLEET[j]![1])) overlaps += 1;
        }
      }
    }
    expect(offRoad).toEqual([]);
    expect(inBuilding).toEqual([]);
    expect(usedBend).toBe(true);
    expect(overlaps).toBe(0);
  });

  it("맵 밖에서 들어온 차가 돌다가 밖으로 나가고, 길이 막혀 멈추지 않는다", () => {
    const traffic = createCampusTraffic(FLEET, seeded(3));
    const { city } = CAMPUS_ROAD_GRID;
    const isEdge = (x: number, z: number) =>
      x < city.minX + 5 || x > city.maxX - 5 || z < city.minZ + 5 || z > city.maxZ - 5;
    const entered = new Set<number>();
    const left = new Set<number>();
    const wasEdge = traffic.poses.map(({ x, z }) => isEdge(x, z));
    let last = traffic.poses.map((pose) => ({ ...pose }));
    for (let frame = 0; frame < 12000; frame += 1) {
      traffic.step(0.05);
      for (const [i, { x, z }] of traffic.poses.entries()) {
        const edge = isEdge(x, z);
        if (edge && !wasEdge[i]) left.add(i);
        if (!edge && wasEdge[i]) entered.add(i);
        wasEdge[i] = edge;
      }
      if (frame % 2000 === 1999) {
        const moved = traffic.poses.filter(
          ({ x, z }, i) => Math.hypot(x - last[i]!.x, z - last[i]!.z) > 5,
        );
        expect(moved.length).toBeGreaterThan(38);
        last = traffic.poses.map((pose) => ({ ...pose }));
      }
    }
    expect(entered.size).toBeGreaterThan(25);
    expect(left.size).toBeGreaterThan(25);
  });

  it("빨간불에는 정지선을 넘지 않고, 신호가 가로·세로·보행 차례로 돈다", () => {
    const traffic = createCampusTraffic(FLEET, seeded(5));
    const seen = new Set<string>();
    const bothOpen: number[] = [];
    let ranRed = 0;
    /** 교차로·방향마다 빨간불이 이어진 시간 */
    const redFor = new Map<string, number>();
    let waited = 0;
    let before = traffic.poses.map((pose) => ({ ...pose }));
    for (let frame = 0; frame < (SIGNAL_CYCLE * 6) / 0.05; frame += 1) {
      const lamps = traffic.signals.map((_, i) => ({
        vertical: traffic.lamp(i, "vertical"),
        horizontal: traffic.lamp(i, "horizontal"),
        walk: traffic.canWalk(i),
      }));
      traffic.step(0.05);
      for (const [i, lamp] of lamps.entries()) {
        for (const axis of ["vertical", "horizontal"] as const) {
          const key = `${i}-${axis}`;
          redFor.set(key, lamp[axis] === "red" ? (redFor.get(key) ?? 0) + 0.05 : 0);
        }
        if (lamp.vertical !== "red" && lamp.horizontal !== "red") bothOpen.push(i);
        if (lamp.walk && (lamp.vertical !== "red" || lamp.horizontal !== "red")) bothOpen.push(i);
        if (lamp.walk) seen.add("walk");
        seen.add(`v-${lamp.vertical}`).add(`h-${lamp.horizontal}`);
      }
      for (const [i, pose] of traffic.poses.entries()) {
        const old = before[i]!;
        const axis: Axis = Math.abs(old.dz) > Math.abs(old.dx) ? "vertical" : "horizontal";
        const front = (p: CarPose, node: { x: number; z: number }) =>
          (node.x - p.x) * old.dx + (node.z - p.z) * old.dz - FLEET[i]![1] / 2;
        const speed = Math.hypot(pose.x - old.x, pose.z - old.z);
        for (const [k, node] of traffic.signals.entries()) {
          if (Math.abs((node.x - old.x) * old.dz - (node.z - old.z) * old.dx) > 3) continue;
          const [was, now] = [front(old, node), front(pose, node)];
          if (lamps[k]![axis] !== "red") continue;
          // 노란불에 들어선 차가 정지선을 막 지나는 동안은 뺀다.
          if (was > 14 && now <= 14 && redFor.get(`${k}-${axis}`)! > 1.5) ranRed += 1;
          if (was > 14 && was < 17 && speed < 1e-6) waited += 1;
        }
      }
      before = traffic.poses.map((pose) => ({ ...pose }));
    }
    expect(bothOpen).toEqual([]);
    expect([...seen].sort()).toEqual([
      "h-green",
      "h-red",
      "h-yellow",
      "v-green",
      "v-red",
      "v-yellow",
      "walk",
    ]);
    expect(ranRed).toBe(0);
    expect(waited).toBeGreaterThan(100);
  });
});
