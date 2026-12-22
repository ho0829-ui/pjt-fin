import { CAMPUS_ROAD_GRID } from "./campusLayout";

/**
 * 캠퍼스 자동차와 신호등. three.js 없이 좌표만 계산한다.
 * 차는 맵 바깥 도로 끝에서 들어와 교차로마다 갈 길을 고르고, 다른 끝으로 나가면 새 차로 바뀐다.
 * 신호는 세로 도로 → 가로 도로 → 보행(모든 차 정지) 순서로 돈다.
 */
export interface CarPose {
  x: number;
  z: number;
  /** 진행 방향 단위 벡터 */
  dx: number;
  dz: number;
}

export type Point = readonly [number, number];

interface Edge {
  to: number;
  /** 출발·도착 노드를 뺀 중간 점 */
  via: readonly Point[];
}

interface Node {
  x: number;
  z: number;
  edges: Edge[];
  /** 맵 바깥으로 이어지는 도로 끝 */
  portal: boolean;
}

interface Segment {
  ax: number;
  az: number;
  dx: number;
  dz: number;
  start: number;
  length: number;
}

type Turn = "straight" | "left" | "right";
export type Axis = "vertical" | "horizontal";
export type Lamp = "green" | "yellow" | "red";

interface Crossing {
  /** 맵 바깥으로 나가는 끝이면 null */
  node: number | null;
  /** 지나온 거리로 잰 교차로 중심 */
  at: number;
  /** 들어오는 길과 나가는 길(`출발>도착`) */
  entry: string;
  exit: string;
  /** 나간 길에서 다음 정지선까지 설 수 있는 길이(m) */
  room: number;
  axis: Axis;
  turn: Turn;
}

interface Car {
  kind: number;
  length: number;
  segments: Segment[];
  routeLength: number;
  travelled: number;
  speed: number;
  crossings: Crossing[];
  pose: CarPose;
  delay: number;
}

/** 신호가 있는 교차로. 다리(legs)는 도로가 이어지는 쪽 */
export interface SignalNode {
  x: number;
  z: number;
  legs: ReadonlyArray<{ dx: number; dz: number }>;
}

/** 신호 한 바퀴(초). 보행 신호는 걷기 시작할 수 있는 시간과 다 건널 때까지의 시간으로 나눈다. */
export const SIGNAL = { green: 9, yellow: 2, clear: 1.5, walk: 3, walkClear: 8 } as const;
const PHASE = SIGNAL.green + SIGNAL.yellow + SIGNAL.clear;
export const SIGNAL_CYCLE = PHASE * 2 + SIGNAL.walk + SIGNAL.walkClear;

/** 오른쪽 차로: 도로 중심선에서 벗어난 거리(m) */
const LANE_OFFSET = 2;
const CRUISE_SPEED = 11;
const ACCELERATION = 7;
const BRAKING = 14;
/** 멈췄을 때 앞차 뒤와 내 앞 사이 거리 */
const BUMPER_GAP = 2.6;
/** 교차로 중심에서 정지선 앞까지, 횡단보도 바깥 끝까지의 거리 */
const STOP_LINE = 14.6;
const CROSSWALK_END = 12.6;
/** 이 거리 안에서는 정지선에 설지 들어갈지 정한다. */
const DECISION = 9;
const TURN_RADIUS = 7;
const MAX_STEP = 0.1;

function buildNetwork(): Node[] {
  const { xs, zs, city, plazaBend } = CAMPUS_ROAD_GRID;
  const nodes: Node[] = [];
  const index = new Map<string, number>();
  const nodeAt = (x: number, z: number, portal = false): number => {
    const key = `${x},${z}`;
    const known = index.get(key);
    if (known !== undefined) return known;
    nodes.push({ x, z, edges: [], portal });
    index.set(key, nodes.length - 1);
    return nodes.length - 1;
  };
  const link = (a: number, b: number, via: readonly Point[] = []): void => {
    nodes[a]!.edges.push({ to: b, via });
    nodes[b]!.edges.push({ to: a, via: [...via].reverse() });
  };
  const chain = (ids: number[]): void => {
    for (let i = 1; i < ids.length; i += 1) link(ids[i - 1]!, ids[i]!);
  };

  const rows = [zs.north, zs.middle, zs.side, zs.south];
  for (const x of xs) {
    chain([
      nodeAt(x, city.minZ, true),
      ...rows.map((z) => nodeAt(x, z)),
      nodeAt(x, city.maxZ, true),
    ]);
  }
  for (const z of rows) {
    const [farLeft, left, right, farRight] = xs.map((x) => nodeAt(x, z)) as [
      number,
      number,
      number,
      number,
    ];
    chain([nodeAt(city.minX, z, true), farLeft, left]);
    chain([right, farRight, nodeAt(city.maxX, z, true)]);
    // 옆길(side)은 캠퍼스 안으로 이어지지 않는다.
    if (z !== zs.side) link(left, right, z === zs.middle ? plazaBend : []);
  }
  return nodes;
}

const samePoint = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6;

/** 직선은 그대로 두고 꺾이는 곳만 둥글린다. */
function roundCorners(points: readonly Point[]): Point[] {
  const result: Point[] = [points[0]!];
  for (let i = 1; i < points.length - 1; i += 1) {
    const [px, pz] = points[i - 1]!;
    const [x, z] = points[i]!;
    const [nx, nz] = points[i + 1]!;
    const before = Math.hypot(x - px, z - pz);
    const after = Math.hypot(nx - x, nz - z);
    const ax = (x - px) / before;
    const az = (z - pz) / before;
    const bx = (nx - x) / after;
    const bz = (nz - z) / after;
    if (ax * bx + az * bz > 0.9999) {
      result.push([x, z]);
      continue;
    }
    const cut = Math.min(TURN_RADIUS, before / 2, after / 2);
    for (let k = 0; k <= 8; k += 1) {
      const t = k / 8;
      const p = (1 - t) * (1 - t);
      const q = 2 * t * (1 - t);
      const r = t * t;
      result.push([
        p * (x - ax * cut) + q * x + r * (x + bx * cut),
        p * (z - az * cut) + q * z + r * (z + bz * cut),
      ]);
    }
  }
  result.push(points[points.length - 1]!);
  return result.filter((point, i) => i === 0 || !samePoint(point, result[i - 1]!));
}

/** 선을 진행 방향 오른쪽으로 옮긴다. */
export function shiftSideways(points: readonly Point[], offset: number): Point[] {
  return points.map(([x, z], i) => {
    const [ax, az] = points[Math.max(0, i - 1)]!;
    const [bx, bz] = points[Math.min(points.length - 1, i + 1)]!;
    const length = Math.hypot(bx - ax, bz - az);
    return [x - ((bz - az) / length) * offset, z + ((bx - ax) / length) * offset];
  });
}

export interface CampusTraffic {
  readonly poses: readonly CarPose[];
  readonly signals: readonly SignalNode[];
  /** 차마다 정한 차종 번호 */
  readonly kinds: readonly number[];
  lamp(signal: number, axis: Axis): Lamp;
  /** 지금 이 교차로의 횡단보도로 걸어 나가도 되는지 */
  canWalk(signal: number): boolean;
  /** 보행 신호등: 초록, 깜박임(건너는 중이면 마저 건넌다), 빨강 */
  walkLamp(signal: number): "walk" | "blink" | "stop";
  step(seconds: number): void;
}

/** @param lengths 차마다의 [차종 번호, 길이(m)] */
export function createCampusTraffic(
  lengths: ReadonlyArray<readonly [kind: number, length: number]>,
  random: () => number = Math.random,
): CampusTraffic {
  const nodes = buildNetwork();
  const portals = nodes.flatMap((node, i) => (node.portal ? [i] : []));
  const signalNodes = nodes.flatMap((node, i) => (node.portal ? [] : [i]));
  const signalIndex = new Map(signalNodes.map((node, i) => [node, i]));
  /** 교차로 안에 있거나 들어가기로 한 차 */
  const inside = new Map<number, Map<Car, Crossing>>(signalNodes.map((node) => [node, new Map()]));
  const cars: Car[] = [];
  let clock = 0;

  /** 교차로마다 시작 시각을 달리해 모든 신호가 한꺼번에 바뀌지 않게 한다. */
  function phaseTime(node: number): number {
    const index = signalIndex.get(node)!;
    return (clock + index * 0.37 * SIGNAL_CYCLE) % SIGNAL_CYCLE;
  }

  function lampAt(node: number, axis: Axis): Lamp {
    const t = phaseTime(node) - (axis === "vertical" ? 0 : PHASE);
    if (t < 0 || t >= SIGNAL.green + SIGNAL.yellow) return "red";
    return t < SIGNAL.green ? "green" : "yellow";
  }

  function pickRoute(): number[] {
    const start = portals[Math.floor(random() * portals.length)]!;
    const route = [start, nodes[start]!.edges[0]!.to];
    while (!nodes[route[route.length - 1]!]!.portal) {
      const here = nodes[route[route.length - 1]!]!;
      const before = nodes[route[route.length - 2]!]!;
      // 한참 돌았으면 바깥으로 나가는 길을 고른다.
      const choices = here.edges.filter((edge) => edge.to !== route[route.length - 2]);
      const exits = choices.filter((edge) => nodes[edge.to]!.portal);
      const pool = route.length > 9 && exits.length > 0 ? exits : choices;
      const weights = pool.map((edge) => {
        const next = nodes[edge.to]!;
        const straight =
          Math.abs(
            (here.x - before.x) * (next.z - here.z) - (here.z - before.z) * (next.x - here.x),
          ) < 1e-6;
        // 캠퍼스 쪽으로 더 자주 들어온다.
        return (straight ? 2 : 1) * (next.portal ? 0.6 : 1.4);
      });
      let roll = random() * weights.reduce((sum, weight) => sum + weight, 0);
      let chosen = pool[pool.length - 1]!;
      for (const [i, weight] of weights.entries()) {
        roll -= weight;
        if (roll <= 0) {
          chosen = pool[i]!;
          break;
        }
      }
      route.push(chosen.to);
    }
    return route;
  }

  const edgeBetween = (from: number, to: number) =>
    nodes[from]!.edges.find((edge) => edge.to === to)!;

  function assignRoute(car: Car): void {
    const route = pickRoute();
    const center: Point[] = [[nodes[route[0]!]!.x, nodes[route[0]!]!.z]];
    for (let i = 1; i < route.length; i += 1) {
      const to = nodes[route[i]!]!;
      center.push(...edgeBetween(route[i - 1]!, route[i]!).via, [to.x, to.z]);
    }
    const lane = shiftSideways(roundCorners(center), LANE_OFFSET);
    car.segments = [];
    car.routeLength = 0;
    for (let i = 1; i < lane.length; i += 1) {
      const [ax, az] = lane[i - 1]!;
      const [bx, bz] = lane[i]!;
      const length = Math.hypot(bx - ax, bz - az);
      if (length < 1e-6) continue;
      car.segments.push({
        ax,
        az,
        dx: (bx - ax) / length,
        dz: (bz - az) / length,
        start: car.routeLength,
        length,
      });
      car.routeLength += length;
    }
    car.crossings = buildCrossings(car, route);
    car.travelled = 0;
    car.speed = CRUISE_SPEED;
    locate(car);
  }

  function buildCrossings(car: Car, route: number[]): Crossing[] {
    let from = 0;
    const crossings = route.slice(1, -1).map((node, k): Crossing => {
      const here = nodes[node]!;
      const [previous, next] = [route[k]!, route[k + 2]!];
      const before = edgeBetween(previous, node).via.at(-1) ?? [
        nodes[previous]!.x,
        nodes[previous]!.z,
      ];
      const after = edgeBetween(node, next).via[0] ?? [nodes[next]!.x, nodes[next]!.z];
      const [ix, iz] = [here.x - before[0], here.z - before[1]];
      const cross = ix * (after[1] - here.z) - iz * (after[0] - here.x);
      // 도는 차와 직진하는 차의 거리를 같은 기준으로 재려고, 꺾기 전 10m 지점에서 10m를 더한다.
      const back = 10 / Math.hypot(ix, iz);
      const at = nearestAlong(car, here.x - ix * back, here.z - iz * back, from) + 10;
      from = at + 1;
      return {
        node,
        at,
        entry: `${previous}>${node}`,
        exit: `${node}>${next}`,
        room: Infinity,
        axis: Math.abs(iz) > Math.abs(ix) ? "vertical" : "horizontal",
        turn: Math.abs(cross) < 1e-3 ? "straight" : cross > 0 ? "right" : "left",
      };
    });
    for (const [i, crossing] of crossings.entries()) {
      const next = crossings[i + 1];
      if (next) crossing.room = next.at - crossing.at - STOP_LINE - CROSSWALK_END;
    }
    // 맵 바깥으로 나가는 마지막 길에서도 앞차를 따라가게 끝점을 하나 둔다.
    const last = crossings[crossings.length - 1]!;
    crossings.push({ ...last, node: null, at: car.routeLength, entry: last.exit, exit: "" });
    return crossings;
  }

  /** 경로에서 `from` 뒤로 (x, z)에 처음 가까워지는 곳 */
  function nearestAlong(car: Car, x: number, z: number, from: number): number {
    let best = Infinity;
    let at = 0;
    for (const segment of car.segments) {
      if (segment.start + segment.length < from) continue;
      const along = Math.min(
        segment.length,
        Math.max(0, (x - segment.ax) * segment.dx + (z - segment.az) * segment.dz),
      );
      const distance = Math.hypot(
        segment.ax + segment.dx * along - x,
        segment.az + segment.dz * along - z,
      );
      if (distance < best - 1e-6) {
        best = distance;
        at = segment.start + along;
      } else if (best < 6 && segment.start > at + 30) {
        break;
      }
    }
    return at;
  }

  function pointAt(car: Car, distance: number): Point {
    let low = 0;
    let high = car.segments.length - 1;
    while (low < high) {
      const mid = (low + high + 1) >> 1;
      if (car.segments[mid]!.start <= distance) low = mid;
      else high = mid - 1;
    }
    const { ax, az, dx, dz, start } = car.segments[low]!;
    return [ax + dx * (distance - start), az + dz * (distance - start)];
  }

  /** 앞뒤 바퀴 자리를 이어 방향을 정한다. 긴 차도 모퉁이에서 부드럽게 돈다. */
  function locate(car: Car): void {
    const half = car.length * 0.32;
    const [fx, fz] = pointAt(car, car.travelled + half);
    const [rx, rz] = pointAt(car, car.travelled - half);
    const span = Math.hypot(fx - rx, fz - rz);
    car.pose.x = (fx + rx) / 2;
    car.pose.z = (fz + rz) / 2;
    car.pose.dx = (fx - rx) / span;
    car.pose.dz = (fz - rz) / span;
  }

  const running = (car: Car) => car.delay <= 0;
  const spacing = (a: Car, b: Car) => (a.length + b.length) / 2 + BUMPER_GAP;

  /** 같은 길에서 앞에 있는 차까지 남은 거리. 좌표가 아니라 다음 교차로 기준 거리로 잰다. */
  function gapAhead(car: Car): number {
    let free = Infinity;
    for (const crossing of car.crossings) {
      const mine = car.travelled - crossing.at;
      if (mine > CROSSWALK_END + car.length) continue;
      if (mine < -400) break;
      for (const other of cars) {
        if (other === car || !running(other)) continue;
        if (Math.abs(other.pose.x - car.pose.x) + Math.abs(other.pose.z - car.pose.z) > 90)
          continue;
        for (const [j, theirs] of other.crossings.entries()) {
          if (theirs.entry !== crossing.entry) continue;
          const place = other.travelled - theirs.at;
          const onEdge = j === 0 || other.travelled > other.crossings[j - 1]!.at;
          const leaving = CROSSWALK_END + other.length;
          if (!onEdge || place <= mine || (place > leaving && theirs.node !== null)) continue;
          free = Math.min(free, place - mine - spacing(car, other));
        }
      }
      if (mine < -60) break;
    }
    return free;
  }

  /** 나가려는 길에 내가 설 자리가 남았는지 */
  function exitHasRoom(car: Car, { exit, room }: Crossing): boolean {
    if (room === Infinity) return true;
    let used = car.length;
    for (const other of cars) {
      if (other === car || !running(other)) continue;
      for (const [j, theirs] of other.crossings.entries()) {
        if (theirs.exit !== exit || theirs.node === null) continue;
        const committed =
          other.travelled > theirs.at || inside.get(theirs.node)!.get(other) === theirs;
        if (committed && other.travelled < other.crossings[j + 1]!.at) {
          used += other.length + BUMPER_GAP;
        }
      }
    }
    return used <= room;
  }

  /** 교차로 안의 차와 부딪히지 않는 길인지. 마주 오는 차와는 어느 한쪽이 좌회전일 때만 엇갈린다. */
  function pathIsClear(crossing: Crossing): boolean {
    for (const other of inside.get(crossing.node!)!.values()) {
      if (other.entry === crossing.entry) continue;
      if (other.axis !== crossing.axis) return false;
      if (other.turn === "left" || crossing.turn === "left") return false;
    }
    return true;
  }

  function freeDistance(car: Car): number {
    let free = gapAhead(car);
    for (const crossing of car.crossings) {
      if (crossing.node === null) break;
      const occupants = inside.get(crossing.node)!;
      const distance = crossing.at - car.travelled;
      if (distance < -(CROSSWALK_END + car.length / 2)) {
        if (occupants.get(car) === crossing) occupants.delete(car);
        continue;
      }
      if (occupants.get(car) === crossing) continue;
      const toLine = distance - STOP_LINE - car.length / 2;
      if (toLine > 45) break;
      const lamp = lampAt(crossing.node, crossing.axis);
      // 마주 오는 차를 기다리던 좌회전은 노란불에 빠져나간다.
      const go = lamp === "green" || (lamp === "yellow" && crossing.turn === "left" && toLine < 1);
      if (
        go &&
        toLine < DECISION &&
        free > toLine &&
        pathIsClear(crossing) &&
        exitHasRoom(car, crossing)
      ) {
        occupants.set(car, crossing);
        continue;
      }
      if (toLine < DECISION || lamp !== "green") free = Math.min(free, toLine);
      break;
    }
    return free;
  }

  function entryIsClear(car: Car): boolean {
    return cars.every(
      (other) =>
        other === car ||
        !running(other) ||
        Math.hypot(other.pose.x - car.pose.x, other.pose.z - car.pose.z) > spacing(car, other) + 6,
    );
  }

  function step(seconds: number): void {
    const dt = Math.min(Math.max(seconds, 0), MAX_STEP);
    if (dt === 0) return;
    clock += dt;
    for (const car of cars) {
      if (!running(car)) {
        car.delay -= dt;
        if (running(car) && !entryIsClear(car)) car.delay = 1;
        continue;
      }
      const free = Math.max(0, freeDistance(car));
      const target = Math.min(CRUISE_SPEED, Math.sqrt(2 * BRAKING * 0.6 * free));
      car.speed =
        target > car.speed
          ? Math.min(target, car.speed + ACCELERATION * dt)
          : Math.max(target, car.speed - BRAKING * dt);
      car.travelled += Math.min(car.speed * dt, free);
      if (car.travelled >= car.routeLength) {
        for (const occupants of inside.values()) occupants.delete(car);
        assignRoute(car);
        car.delay = 0.5 + random() * 4;
        continue;
      }
      locate(car);
    }
  }

  for (const [i, [kind, length]] of lengths.entries()) {
    const car: Car = {
      kind,
      length,
      segments: [],
      routeLength: 0,
      travelled: 0,
      speed: 0,
      crossings: [],
      pose: { x: 0, z: 0, dx: 0, dz: 1 },
      delay: 0,
    };
    // 처음부터 맵 곳곳에 차가 있도록 길 중간에서 시작한다. 교차로와 다른 차는 피한다.
    for (let attempt = 0; attempt < 40; attempt += 1) {
      assignRoute(car);
      car.travelled = car.routeLength * (0.1 + random() * 0.75);
      locate(car);
      const atCrossing = car.crossings.some(
        ({ at }) => Math.abs(at - car.travelled) < STOP_LINE + length,
      );
      if (!atCrossing && entryIsClear(car)) break;
      if (attempt === 39) {
        assignRoute(car);
        car.delay = 1 + i;
      }
    }
    cars.push(car);
  }

  // 차 객체의 pose는 바뀌지 않는 참조다. 아직 들어오지 않은 차는 맵 바깥 도로 끝에 서 있다.
  const poses = cars.map((car) => car.pose);
  return {
    poses,
    kinds: cars.map((car) => car.kind),
    signals: signalNodes.map((node) => ({
      x: nodes[node]!.x,
      z: nodes[node]!.z,
      legs: nodes[node]!.edges.map(({ to, via }) => {
        const [x, z] = via[0] ?? [nodes[to]!.x, nodes[to]!.z];
        const length = Math.hypot(x - nodes[node]!.x, z - nodes[node]!.z);
        return { dx: (x - nodes[node]!.x) / length, dz: (z - nodes[node]!.z) / length };
      }),
    })),
    lamp: (signal, axis) => lampAt(signalNodes[signal]!, axis),
    canWalk(signal) {
      const node = signalNodes[signal]!;
      const t = phaseTime(node) - PHASE * 2;
      return t >= 0 && t < SIGNAL.walk && inside.get(node)!.size === 0;
    },
    walkLamp(signal) {
      const t = phaseTime(signalNodes[signal]!) - PHASE * 2;
      return t < 0 ? "stop" : t < SIGNAL.walk ? "walk" : "blink";
    },
    step,
  };
}
