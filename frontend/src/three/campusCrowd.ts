import {
  CAMPUS_BENCHES,
  CAMPUS_CHATS,
  CAMPUS_MATS,
  CAMPUS_RIDES,
  CAMPUS_TRACK,
} from "./campusPaths";
import type { Point } from "./campusTraffic";

/**
 * 길을 따라 걷지 않는 사람들: 트랙 러너, 쉬는 사람, 자전거와 보드. three.js 없이 좌표만 계산한다.
 */
export interface CrowdPose {
  x: number;
  z: number;
  dx: number;
  dz: number;
  /** 움직인 거리(m). 다리와 페달 움직임에 쓴다. */
  stride: number;
  /** 지금 속도(m/s). 쉬는 사람은 0이다. */
  speed: number;
  posture: "run" | "stand" | "bench" | "mat" | "bike" | "board";
  /** 발이나 엉덩이가 닿는 바닥 높이 */
  ground: number;
  /** 경사면에서 진행 방향과 옆으로 기운 각도(rad) */
  pitch?: number;
  bank?: number;
}

interface Route {
  points: readonly Point[];
  /** 각 점까지의 거리. 마지막 값이 전체 길이다. */
  starts: number[];
}

interface Rider {
  pose: CrowdPose;
  route: Route;
  distance: number;
  speed: number;
  cruise: number;
  base: number;
  rise?: (x: number, z: number) => number;
}

type Passerby = Readonly<{ x: number; z: number; dx: number; dz: number; walking: boolean }>;

export interface CampusCrowd {
  readonly poses: readonly CrowdPose[];
  /** walkers는 자전거와 보드가 비켜 갈 보행자다. */
  step(seconds: number, walkers?: readonly Passerby[]): void;
  /** 보행자가 비켜야 하는 자전거와 보드 */
  readonly riders: readonly CrowdPose[];
}

const RUNNERS_PER_LANE = [5, 4, 4];
const RUNNER_SPEED = [3.1, 3.6, 4.1];
const RIDER_ACCELERATION = 2.4;
const RIDER_BRAKING = 7;

/** 앞길을 살피는 거리(m) */
const LOOK_AHEAD = [0.3, 0.8, 1.4, 2, 2.7, 3.4, 4.2, 5, 6];

const heading = (degrees: number) => {
  const angle = (degrees * Math.PI) / 180;
  return { dx: Math.cos(angle), dz: -Math.sin(angle) };
};

function buildRoute(points: readonly Point[]): Route {
  const starts = [0];
  points.forEach(([x, z], i) => {
    const [nx, nz] = points[(i + 1) % points.length]!;
    starts.push(starts[i]! + Math.hypot(nx - x, nz - z));
  });
  return { points, starts };
}

/** 트랙 한 바퀴. 위에서 볼 때 반시계 방향이다. */
function trackLane(radius: number): Point[] {
  const { x, z, half } = CAMPUS_TRACK;
  return [0, 1].flatMap((end) =>
    Array.from({ length: 25 }, (_, i) => {
      const angle = Math.PI * (end + i / 24);
      return [
        x + radius * Math.cos(angle),
        z + (end === 0 ? -half : half) - radius * Math.sin(angle),
      ] as const;
    }),
  );
}

/** 길을 따라 distance만큼 간 자리와 방향 */
function pointAt({ points, starts }: Route, distance: number) {
  const along = distance % starts[points.length]!;
  let i = 1;
  while (i < points.length && starts[i]! < along) i += 1;
  const [ax, az] = points[i - 1]!;
  const [bx, bz] = points[i % points.length]!;
  const length = starts[i]! - starts[i - 1]!;
  const t = (along - starts[i - 1]!) / length;
  return {
    x: ax + (bx - ax) * t,
    z: az + (bz - az) * t,
    dx: (bx - ax) / length,
    dz: (bz - az) / length,
  };
}

function locate({ pose, route, distance, base, rise }: Rider): void {
  Object.assign(pose, pointAt(route, distance));
  if (!rise) return;
  const { x, z, dx, dz } = pose;
  const step = 0.4;
  const slopeX = (rise(x + step, z) - rise(x - step, z)) / (2 * step);
  pose.ground = base + rise(x, z);
  const slopeZ = (rise(x, z + step) - rise(x, z - step)) / (2 * step);
  pose.pitch = Math.atan(slopeX * dx + slopeZ * dz);
  pose.bank = Math.atan(slopeX * dz - slopeZ * dx);
}

/** 높이 올라갈수록 느려지고 내려오면 다시 빨라진다. */
const climb = ({ pose, base }: Rider) => Math.sqrt(Math.max(0.12, 1 - (pose.ground - base) / 2));

/** 쉬는 사람들. 움직이지 않는다. */
export function restingPeople(random: () => number): CrowdPose[] {
  const people: CrowdPose[] = [];
  const add = (
    x: number,
    z: number,
    degrees: number,
    posture: CrowdPose["posture"],
    ground: number,
  ) => people.push({ x, z, ...heading(degrees), stride: random() * 6, speed: 0, posture, ground });

  CAMPUS_BENCHES.forEach(([x, z, facing], i) => {
    const { dx, dz } = heading(facing);
    const seats = i % 3 === 0 ? [0.55, -0.55] : i % 3 === 1 ? [0.45] : [-0.5];
    for (const side of seats) add(x - dz * side, z + dx * side, facing, "bench", 0.98);
  });
  CAMPUS_MATS.forEach(([x, z, turned], i) => {
    const { dx, dz } = heading(turned);
    for (const side of i % 2 === 0 ? [0.9, -0.9] : [-0.6]) {
      add(x + dx * side, z + dz * side, turned + (side > 0 ? 200 : -20), "mat", 0.54);
    }
  });
  for (const [x, z, count] of CAMPUS_CHATS) {
    const first = random() * 360;
    for (let k = 0; k < count; k += 1) {
      const angle = first + (360 * k) / count;
      const { dx, dz } = heading(angle);
      add(x + dx * 0.62, z + dz * 0.62, angle + 180, "stand", 0.32);
    }
  }
  return people;
}

export function createCampusCrowd(random: () => number = Math.random): CampusCrowd {
  const place = (
    points: readonly Point[],
    count: number,
    speed: number,
    posture: CrowdPose["posture"],
    ground: number,
    rise?: Rider["rise"],
  ): Rider[] => {
    const route = buildRoute(points);
    const length = route.starts[points.length]!;
    const first = random();
    return Array.from({ length: count }, (_, k) => {
      // 고르게 띄우되 너무 반듯해 보이지 않게 조금 흩는다.
      const slot = (first + (k + (random() - 0.5) * 0.5) / count + 1) % 1;
      const pose: CrowdPose = {
        x: 0,
        z: 0,
        dx: 1,
        dz: 0,
        stride: random() * 6,
        speed,
        posture,
        ground,
      };
      const rider = {
        pose,
        route,
        distance: slot * length,
        speed,
        cruise: speed,
        base: ground,
        rise,
      };
      locate(rider);
      return rider;
    });
  };

  const runners = CAMPUS_TRACK.lanes.flatMap((radius, i) =>
    place(trackLane(radius), RUNNERS_PER_LANE[i]!, RUNNER_SPEED[i]!, "run", 0.52),
  );
  const loops = CAMPUS_RIDES.map(({ kind, count, speed, ground, points, rise }) =>
    place(points, count, speed, kind, ground, rise),
  );

  function step(seconds: number, walkers: readonly Passerby[] = []): void {
    const dt = Math.min(Math.max(seconds, 0), 0.1);
    const advance = (rider: Rider, speed: number) => {
      const length = rider.route.starts[rider.route.points.length]!;
      rider.speed = speed;
      rider.pose.speed = speed;
      rider.distance = (rider.distance + speed * dt) % length;
      rider.pose.stride += speed * dt;
      locate(rider);
    };
    for (const runner of runners) advance(runner, runner.cruise);

    for (const riders of loops) {
      for (const rider of riders) {
        const { pose, route } = rider;
        const near = walkers.filter(
          ({ x, z }) => Math.abs(x - pose.x) < 9 && Math.abs(z - pose.z) < 9,
        );
        const length = route.starts[route.points.length]!;
        /** 앞쪽으로 비어 있는 거리 */
        let free = Infinity;
        for (const other of riders) {
          if (other === rider) continue;
          const gap = (other.distance - rider.distance + length) % length;
          free = Math.min(free, gap - 3.2);
        }
        // 앞으로 지나갈 자리에 사람이 있거나 곧 들어오면 그 앞에서 기다린다.
        const path =
          near.length > 0 ? LOOK_AHEAD.map((s) => pointAt(route, rider.distance + s)) : [];
        for (const walker of near) {
          const { walking } = walker;
          const reach = walking ? 1.05 : 0.8;
          for (const later of walking ? [0, 0.7, 1.4, 2.1] : [0]) {
            const [x, z] = [walker.x + walker.dx * later, walker.z + walker.dz * later];
            const hit = path.findIndex((p) => Math.hypot(p.x - x, p.z - z) < reach);
            if (hit >= 0) free = Math.min(free, LOOK_AHEAD[hit]! - 1.2);
          }
        }
        const allowed = Math.sqrt(2 * RIDER_BRAKING * 0.5 * Math.max(0, free));
        const wanted = Math.min(rider.cruise * climb(rider), allowed);
        advance(
          rider,
          wanted < rider.speed
            ? Math.max(wanted, rider.speed - RIDER_BRAKING * dt)
            : Math.min(wanted, rider.speed + RIDER_ACCELERATION * dt),
        );
      }
    }
  }

  const riders = loops.flat().map(({ pose }) => pose);
  const running = runners.map(({ pose }) => pose);
  return { poses: [...running, ...riders, ...restingPeople(random)], riders, step };
}
