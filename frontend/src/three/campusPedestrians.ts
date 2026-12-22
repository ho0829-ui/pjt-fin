import { CAMPUS_ROAD_GRID } from "./campusLayout";
import { CAMPUS_DOORS, CAMPUS_WALKS } from "./campusPaths";
import { type CampusTraffic, type Point, shiftSideways } from "./campusTraffic";

/**
 * 인도와 횡단보도를 걷는 사람들. three.js 없이 좌표만 계산한다.
 * 횡단보도에서는 보행 신호를 기다렸다가 건넌다.
 */
export interface WalkerPose {
  x: number;
  z: number;
  dx: number;
  dz: number;
  /** 걸은 거리(m). 다리 움직임에 쓴다. */
  stride: number;
  walking: boolean;
  /** 맵 끝에서 나타나고 사라질 때 0~1 */
  scale: number;
}

interface PathEdge {
  to: number;
  points: readonly Point[];
  length: number;
  /** 횡단보도면 신호 번호 */
  signal: number | null;
}

interface PathNode {
  x: number;
  z: number;
  edges: PathEdge[];
  /** 사람이 나타나고 사라지는 끝. 맵 바깥이거나 건물 문이다. */
  exit: "edge" | "door" | null;
}

interface Walker {
  from: number;
  edge: PathEdge;
  distance: number;
  speed: number;
  /** 길 가운데에서 벗어난 정도와, 신호를 기다릴 때 물러선 거리 */
  offset: number;
  back: number;
  pause: number;
  /** 자전거에 막혀 서 있던 시간(초) */
  blocked: number;
  pose: WalkerPose;
}

/** 도로 중심에서 인도 가운데까지, 교차로 중심에서 횡단보도 가운데까지 */
const SIDEWALK = 5.55;
export const CROSSWALK = 10.3;
const EXIT_DISTANCE = 75;
const MIN_CROSSING_SPEED = 1.55;

const distanceOf = (points: readonly Point[]) =>
  points.reduce(
    (sum, [x, z], i) =>
      i === 0 ? 0 : sum + Math.hypot(x - points[i - 1]![0], z - points[i - 1]![1]),
    0,
  );

export function buildWalkways(signals: CampusTraffic["signals"]): PathNode[] {
  let links: { points: readonly Point[]; signal: number | null; exit: PathNode["exit"] }[] = [];
  const link = (
    points: readonly Point[],
    signal: number | null = null,
    exit: PathNode["exit"] = null,
  ): void => {
    links.push({ points, signal, exit });
  };
  /** 가까운 길을 찾아 그 자리에서 둘로 나누고 나눈 점을 돌려준다. 없으면 그대로 둔다. */
  const join = (point: Point): Point => {
    let best = { distance: 4.5, index: -1, at: 0, point };
    links.forEach(({ points, signal }, index) => {
      if (signal !== null) return;
      for (let i = 1; i < points.length; i += 1) {
        const [ax, az] = points[i - 1]!;
        const [bx, bz] = points[i]!;
        const square = (bx - ax) ** 2 + (bz - az) ** 2;
        const along = ((point[0] - ax) * (bx - ax) + (point[1] - az) * (bz - az)) / square;
        const t = Math.min(1, Math.max(0, along));
        const [x, z] = [ax + (bx - ax) * t, az + (bz - az) * t];
        const distance = Math.hypot(x - point[0], z - point[1]);
        if (distance < best.distance) best = { distance, index, at: i, point: [x, z] };
      }
    });
    const found = links[best.index];
    if (!found) return point;
    const { points } = found;
    const near = (end: Point) => Math.hypot(end[0] - best.point[0], end[1] - best.point[1]) < 0.6;
    for (const end of [points[0]!, points[points.length - 1]!]) if (near(end)) return end;
    links = [
      ...links.filter((other) => other !== found),
      { ...found, points: [...points.slice(0, best.at), best.point], exit: null },
      { ...found, points: [best.point, ...points.slice(best.at)] },
    ];
    return best.point;
  };

  signals.forEach(({ x, z, legs }, index) => {
    /** 다리 쪽 횡단보도에서 side 방향 끝 */
    const end = (leg: { dx: number; dz: number }, sx: number, sz: number): Point => [
      x + leg.dx * CROSSWALK + sx * SIDEWALK,
      z + leg.dz * CROSSWALK + sz * SIDEWALK,
    ];
    for (const leg of legs) {
      const [px, pz] = [-leg.dz, leg.dx];
      link([end(leg, px, pz), end(leg, -px, -pz)], index);
      // 모퉁이: 옆 다리로, 옆 다리가 없으면(T자) 맞은편 다리로 이어진다.
      for (const side of [1, -1]) {
        const beside = legs.find((o) => o.dx * px * side + o.dz * pz * side > 0.9);
        const across = legs.find((o) => o.dx * leg.dx + o.dz * leg.dz < -0.9);
        const here = end(leg, px * side, pz * side);
        if (beside && side === 1) link([here, end(beside, leg.dx, leg.dz)]);
        else if (!beside && across && leg.dx + leg.dz > 0) {
          link([here, end(across, px * side, pz * side)]);
        }
      }

      // 다음 교차로까지의 인도
      const next = signals
        .map((o) => ({ o, along: (o.x - x) * leg.dx + (o.z - z) * leg.dz }))
        .filter(
          ({ o, along }) => along > 1 && Math.abs((o.x - x) * leg.dz - (o.z - z) * leg.dx) < 1,
        )
        .sort((a, b) => a.along - b.along)[0];
      const reach = next ? next.along - CROSSWALK : CROSSWALK + EXIT_DISTANCE;
      if (next && leg.dx + leg.dz < 0) continue;
      const { plazaBend, zs, xs } = CAMPUS_ROAD_GRID;
      const bends = z === zs.middle && x === xs[1] && leg.dx > 0;
      const center: Point[] = [
        [x + leg.dx * CROSSWALK, z + leg.dz * CROSSWALK],
        ...(bends ? plazaBend : []),
        [x + leg.dx * reach, z + leg.dz * reach],
      ];
      for (const side of [SIDEWALK, -SIDEWALK]) {
        link(shiftSideways(center, side), null, next ? null : "edge");
      }
    }
  });

  for (const walk of CAMPUS_WALKS) {
    const start = join(walk[0]!);
    const end = join(walk[walk.length - 1]!);
    link([start, ...walk.slice(1, -1), end]);
  }
  for (const door of CAMPUS_DOORS) link([join(door[0]!), ...door.slice(1)], null, "door");

  const nodes: PathNode[] = [];
  const nodeAt = ([x, z]: Point, exit: PathNode["exit"]): number => {
    const known = nodes.findIndex((node) => Math.hypot(node.x - x, node.z - z) < 0.3);
    if (known >= 0) return known;
    nodes.push({ x, z, edges: [], exit });
    return nodes.length - 1;
  };
  for (const { points: raw, signal, exit } of links) {
    // 꼭짓점에서 길을 나누면 같은 점이 겹친다. 길이 0인 구간은 방향이 없어 지운다.
    const points = raw.filter(
      ([x, z], i) => i === 0 || Math.hypot(x - raw[i - 1]![0], z - raw[i - 1]![1]) > 1e-3,
    );
    const length = distanceOf(points);
    if (length < 0.3) continue;
    const a = nodeAt(points[0]!, null);
    const b = nodeAt(points[points.length - 1]!, exit);
    nodes[a]!.edges.push({ to: b, points, length, signal });
    nodes[b]!.edges.push({ to: a, points: [...points].reverse(), length, signal });
  }
  return nodes;
}

type Passing = Readonly<Pick<WalkerPose, "x" | "z" | "dx" | "dz"> & { speed: number }>;

export interface CampusPedestrians {
  readonly poses: readonly WalkerPose[];
  /** riders가 바로 앞을 지나가면 멈춰서 먼저 보낸다. */
  step(seconds: number, riders?: readonly Passing[]): void;
}

export function createCampusPedestrians(
  count: number,
  traffic: Pick<CampusTraffic, "signals" | "canWalk">,
  random: () => number = Math.random,
): CampusPedestrians {
  const nodes = buildWalkways(traffic.signals);
  // 문은 여러 번 넣어 맵 가장자리보다 자주 드나들게 한다.
  const exits = nodes.flatMap((node, i) =>
    node.exit === "door" ? Array.from({ length: 14 }, () => i) : node.exit ? [i] : [],
  );
  // 캠퍼스 블록 안쪽에 사람이 더 많이 모이게 한다.
  const onCampus = ({ x, z }: PathNode) => x > -90 && x < 73 && z > -106 && z < 77;
  const pick = <T>(items: readonly T[]) => items[Math.floor(random() * items.length)]!;

  function chooseEdge(at: number, cameFrom: number | null): PathEdge {
    const { edges } = nodes[at]!;
    const ahead = edges.filter((edge) => edge.to !== cameFrom);
    const pool = ahead.length > 0 ? ahead : edges;
    const weights = pool.map((edge) => {
      const target = nodes[edge.to]!;
      if (target.exit) return 0.3;
      return edge.signal !== null ? 0.25 : onCampus(target) ? 1.8 : 0.7;
    });
    let roll = random() * weights.reduce((sum, weight) => sum + weight, 0);
    for (const [i, weight] of weights.entries()) {
      roll -= weight;
      if (roll <= 0) return pool[i]!;
    }
    return pool[pool.length - 1]!;
  }

  function locate({ edge, distance, offset, back, pose }: Walker): void {
    // 신호를 기다리는 동안에는 횡단보도 앞에서 조금 물러서 있다.
    let left = distance;
    let i = 1;
    let [ax, az] = edge.points[0]!;
    let [bx, bz] = edge.points[1]!;
    let span = Math.hypot(bx - ax, bz - az);
    while (left > span && i < edge.points.length - 1) {
      left -= span;
      i += 1;
      [ax, az] = [bx, bz];
      [bx, bz] = edge.points[i]!;
      span = Math.hypot(bx - ax, bz - az);
    }
    const dx = (bx - ax) / span;
    const dz = (bz - az) / span;
    const retreat = edge.signal === null ? 0 : back * Math.max(0, 1 - distance / 2);
    pose.x = ax + dx * (left - retreat) - dz * offset;
    pose.z = az + dz * (left - retreat) + dx * offset;
    pose.dx = dx;
    pose.dz = dz;
  }

  function enter(walker: Walker, at: number, cameFrom: number | null): void {
    walker.from = at;
    walker.edge = chooseEdge(at, cameFrom);
    walker.offset = Math.abs(walker.offset);
    walker.distance = 0;
  }

  const starts = nodes.flatMap((node, from) =>
    node.edges.filter((edge) => edge.signal === null).map((edge) => ({ from, edge })),
  );
  const campus = starts.filter(
    ({ from, edge }) => onCampus(nodes[from]!) && onCampus(nodes[edge.to]!),
  );
  const outside = starts.filter((start) => !campus.includes(start));
  function pickByLength(items: typeof starts): (typeof starts)[number] {
    let roll = random() * items.reduce((sum, { edge }) => sum + edge.length, 0);
    return items.find(({ edge }) => (roll -= edge.length) <= 0) ?? items[items.length - 1]!;
  }

  const walkers = Array.from({ length: count }, (_, i): Walker => {
    // 열에 여덟은 캠퍼스 안에서 시작한다. 긴 길일수록 사람이 많게 고른다.
    const { from, edge } = pickByLength(i % 5 === 0 ? outside : campus);
    const walker: Walker = {
      from,
      edge,
      // 횡단보도 위에서 시작하면 신호를 어기게 되므로 인도에서만 흩어 놓는다.
      distance: random() * edge.length,
      speed: 1.25 + random() * 0.6,
      // 오른쪽으로 비켜 걸어 마주 오는 사람과 겹치지 않는다.
      offset: 0.1 + random() * 0.45,
      back: random() * 0.5,
      pause: 0,
      blocked: 0,
      pose: { x: 0, z: 0, dx: 0, dz: 1, stride: random() * 3, walking: true, scale: 1 },
    };
    locate(walker);
    return walker;
  });

  /** 자전거와 마주 서서 서로 못 가면 온 길로 돌아간다. */
  function turnBack(walker: Walker): void {
    const { from, edge } = walker;
    const back = nodes[edge.to]!.edges.find(
      (other) => other.to === from && Math.abs(other.length - edge.length) < 1e-6,
    )!;
    walker.from = edge.to;
    walker.edge = back;
    walker.distance = edge.length - walker.distance;
    walker.offset = -walker.offset;
    walker.blocked = 0;
    locate(walker);
  }

  /** 자전거가 내 앞 한 걸음 안에 있는지. 이미 비켜 지나간 것은 보지 않는다. */
  function isBlocked({ x, z, dx, dz }: WalkerPose, riders: readonly Passing[]): boolean {
    return riders.some((rider) => {
      const [ox, oz] = [rider.x - x, rider.z - z];
      if (Math.abs(ox) > 2.4 || Math.abs(oz) > 2.4) return false;
      return [0, Math.min(0.6, rider.speed * 0.2)].some((ahead) => {
        const [px, pz] = [ox + rider.dx * ahead, oz + rider.dz * ahead];
        const along = px * dx + pz * dz;
        return along > 0 && along < 1.6 && Math.abs(px * dz - pz * dx) < 1;
      });
    });
  }

  function step(seconds: number, riders: readonly Passing[] = []): void {
    const dt = Math.min(Math.max(seconds, 0), 0.1);
    for (const walker of walkers) {
      const { pose } = walker;
      if (walker.pause > 0) {
        walker.pause -= dt;
        pose.walking = false;
        continue;
      }
      const { edge } = walker;
      if (edge.signal !== null && walker.distance === 0 && !traffic.canWalk(edge.signal)) {
        pose.walking = false;
        locate(walker);
        continue;
      }
      if (edge.signal === null && riders.length > 0 && isBlocked(pose, riders)) {
        pose.walking = false;
        walker.blocked += dt;
        if (walker.blocked > 2) turnBack(walker);
        continue;
      }
      walker.blocked = 0;
      pose.walking = true;
      const speed =
        edge.signal === null ? walker.speed : Math.max(walker.speed, MIN_CROSSING_SPEED);
      walker.distance += speed * dt;
      pose.stride += speed * dt;
      const toExit = Math.min(
        nodes[walker.from]!.exit ? walker.distance : Infinity,
        nodes[edge.to]!.exit ? edge.length - walker.distance : Infinity,
      );
      pose.scale = Math.min(1, Math.max(0, toExit / 3));
      if (walker.distance < edge.length) {
        locate(walker);
        continue;
      }
      if (nodes[edge.to]!.exit) {
        walker.pause = 1 + random() * 6;
        pose.scale = 0;
        enter(walker, pick(exits), null);
        locate(walker);
        continue;
      }
      enter(walker, edge.to, walker.from);
      locate(walker);
    }
  }

  return { poses: walkers.map((walker) => walker.pose), step };
}
