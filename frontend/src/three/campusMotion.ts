import * as THREE from "three";

/**
 * 건물의 움직이는 부품. 무엇이 어떻게 움직일지는 모델(campus.py moving)이 부품마다 적어 두고,
 * 여기서는 그 값대로 시각 t(초)의 자세를 계산한다.
 */
interface MotionData {
  motion: "spin" | "sweep" | "belt" | "path" | "flip" | "steam" | "clock";
  axis: [number, number, number];
  /** spin: rad/s, belt: m/s */
  speed?: number;
  /** sweep: 가운데(center)에서 양쪽으로 벌어지는 각도 */
  swing?: number;
  center?: number;
  period?: number;
  /** 0~1. 같은 부품끼리 엇갈리게 한다. */
  phase?: number;
  /** belt: 한 바퀴 거리. 양 끝은 기계 안이라 처음으로 돌아가는 모습이 보이지 않는다. */
  travel?: number;
  /** steam: 올라가는 높이, path: 위아래로 흔들리는 폭 */
  lift?: number;
  /** flip: 펼친 책 면이 기운 각도 */
  tilt?: number;
  /** path: 지나가는 점 [x, y, z, x, y, z, …] */
  points?: number[];
  /** path: 1이면 가는 쪽을 바라본다. 부품은 +X를 보고 만든다. */
  face?: number;
  hand?: "hour" | "minute";
}

const TURN = Math.PI * 2;
const smooth = (t: number) => {
  const k = Math.min(1, Math.max(0, t));
  return k * k * (3 - 2 * k);
};
const wrap = (value: number, length: number) => ((value % length) + length) % length;

/** 길 위의 자리. 점 사이를 고르게 나눠 가고, 끝나면 처음으로 이어진다. */
export function alongPath(
  points: ArrayLike<number>,
  progress: number,
): { x: number; y: number; z: number; dx: number; dz: number } {
  const count = Math.floor(points.length / 3);
  const at = wrap(progress, 1) * count;
  const from = (Math.floor(at) % count) * 3;
  const to = ((Math.floor(at) + 1) % count) * 3;
  const [ax, ay, az] = [points[from]!, points[from + 1]!, points[from + 2]!];
  const [bx, by, bz] = [points[to]!, points[to + 1]!, points[to + 2]!];
  const t = at - Math.floor(at);
  return {
    x: ax + (bx - ax) * t,
    y: ay + (by - ay) * t,
    z: az + (bz - az) * t,
    dx: bx - ax,
    dz: bz - az,
  };
}

/** 시곗바늘이 12시에서 시계 방향으로 돈 각도 */
export function clockAngle(hand: "hour" | "minute", now: Date): number {
  const minutes = now.getMinutes() + now.getSeconds() / 60;
  return hand === "minute"
    ? (minutes / 60) * TURN
    : (((now.getHours() % 12) + minutes / 60) / 12) * TURN;
}

export interface CampusMotion {
  /** 시작한 뒤 seconds초의 자세로 놓는다. */
  update(seconds: number, now?: Date): void;
}

export function createCampusMotion(model: THREE.Object3D): CampusMotion {
  const movers: ((seconds: number, now: Date) => void)[] = [];
  model.traverse((object) => {
    const data = object.userData as Partial<MotionData>;
    if (!data.motion || !data.axis) return;
    const { speed = 0, swing = 0, center = 0, period = 1, phase = 0, lift = 0 } = data;
    const axis = new THREE.Vector3(...data.axis);
    const home = object.position.clone();
    const homeTurn = object.quaternion.clone();
    const homeScale = object.scale.clone();
    /** 움직이는 방향. 부품이 놓인 방향을 따른다. */
    const along = axis.clone().applyQuaternion(homeTurn);
    const turn = new THREE.Quaternion();

    const rotate = (angle: number) => {
      object.quaternion.copy(homeTurn).multiply(turn.setFromAxisAngle(axis, angle));
    };
    const shift = (distance: number) => {
      object.position.copy(home).addScaledVector(along, distance);
    };

    switch (data.motion) {
      case "spin":
        movers.push((t) => rotate((speed * t) % TURN));
        break;
      case "sweep":
        movers.push((t) => rotate(center + swing * Math.sin((t / period + phase) * TURN)));
        break;
      case "belt": {
        const { travel = 1 } = data;
        movers.push((t) => shift(wrap(speed * t + phase * travel, travel)));
        break;
      }
      case "path": {
        const { points = [], face = 0 } = data;
        if (points.length < 6) break;
        const count = Math.floor(points.length / 3);
        movers.push((t) => {
          const progress = t / period + phase;
          const at = alongPath(points, progress);
          object.position.set(at.x, at.y + Math.sin(t * 2.2 + phase * 40) * lift, at.z);
          if (!face) return;
          // 앞뒤 구간의 방향을 섞어 꺾이지 않고 부드럽게 돈다.
          const next = alongPath(points, progress + 1 / count);
          const k = wrap(progress, 1) * count;
          const t2 = k - Math.floor(k);
          const dx = at.dx + (next.dx - at.dx) * t2;
          const dz = at.dz + (next.dz - at.dz) * t2;
          if (dx || dz) rotate(Math.atan2(-dz, dx));
        });
        break;
      }
      case "flip":
        // 오른쪽 책장을 위로 들어 왼쪽에 내려놓고 잠시 쉰다. 양쪽 모두 책 면에 붙게 tilt만큼 더 눕는다.
        // 책 양쪽이 같은 모양이라 되돌아간 티가 나지 않는다.
        movers.push((t) => {
          const { tilt = 0 } = data;
          rotate(tilt - smooth(wrap(t / period, 1) * 2) * (Math.PI + tilt * 2));
        });
        break;
      case "steam":
        movers.push((t) => {
          const rise = wrap(t / period + phase, 1);
          shift(rise * lift);
          object.scale.copy(homeScale).multiplyScalar(Math.max(0.01, Math.sin(rise * Math.PI)));
        });
        break;
      case "clock": {
        const { hand = "hour" } = data;
        movers.push((_t, now) => rotate(-clockAngle(hand, now)));
        break;
      }
    }
  });
  return {
    update(seconds, now = new Date()) {
      for (const move of movers) move(seconds, now);
    },
  };
}
