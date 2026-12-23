import type { BenchPlacement } from "./types";

export const MAX_BENCH_SLOTS = 12;
export const FLAGSHIP_SCALE = 1.3;
export const MIN_BENCH_DISTANCE = 1.6;

const ARC_CENTER_Z = 3.0;
const ARC_RADIUS_WITH_FLAGSHIP = 6.8;
const ARC_RADIUS_WITHOUT_FLAGSHIP = 7.2;
const FLAGSHIP_Z = 0.4;

export interface CameraRig {
  radius: number;
  height: number;
  fov: number;
}

/** 실험대 8개 이하일 때 카메라(처음 값). */
export const CAMERA_RIG_NEAR: CameraRig = { radius: 9.4, height: 5.2, fov: 44 };
/** 실험대 12개일 때 카메라: 양 끝 실험대가 1440×900 캔버스 안에 들어오는 거리. */
export const CAMERA_RIG_FAR: CameraRig = { radius: 12.2, height: 6.2, fov: 46 };
const CAMERA_RIG_NEAR_MAX_COUNT = 8;

/**
 * 배치된 실험대 수에 맞춘 카메라 반경·높이·FOV.
 * 8개 이하는 가까운 값, 12개는 먼 값, 9~11개는 그 사이를 선형으로 잇는다.
 */
export function cameraRigForBenchCount(count: number): CameraRig {
  const n = Math.min(Math.max(Math.floor(count) || 0, 0), MAX_BENCH_SLOTS);
  if (n <= CAMERA_RIG_NEAR_MAX_COUNT) return { ...CAMERA_RIG_NEAR };
  const t = (n - CAMERA_RIG_NEAR_MAX_COUNT) / (MAX_BENCH_SLOTS - CAMERA_RIG_NEAR_MAX_COUNT);
  const lerp = (a: number, b: number) => a + (b - a) * t;
  return {
    radius: lerp(CAMERA_RIG_NEAR.radius, CAMERA_RIG_FAR.radius),
    height: lerp(CAMERA_RIG_NEAR.height, CAMERA_RIG_FAR.height),
    fov: lerp(CAMERA_RIG_NEAR.fov, CAMERA_RIG_FAR.fov),
  };
}

/**
 * 실험대 좌표를 계산하는 순수 함수.
 * - 최대 12개까지 배치한다(초과 시 경고 후 12개만 반환).
 * - 대표 실험대는 정면 중앙·1.3배 크기로 배치한다.
 * - 나머지는 좌우 반원 호 위에 겹치지 않게 배치한다.
 */
export function layoutBenches(count: number, flagshipIndex = 0): BenchPlacement[] {
  const safeCount = Math.floor(count);
  if (!Number.isFinite(safeCount) || safeCount <= 0) {
    return [];
  }

  let effectiveCount = safeCount;
  if (effectiveCount > MAX_BENCH_SLOTS) {
    if (import.meta.env?.DEV) {
      console.warn(
        `[S12] 실험대 수(${effectiveCount})가 최대 슬롯(${MAX_BENCH_SLOTS})을 넘어 앞 ${MAX_BENCH_SLOTS}개만 배치합니다.`,
      );
    }
    effectiveCount = MAX_BENCH_SLOTS;
  }

  const hasFlagship = flagshipIndex >= 0 && flagshipIndex < effectiveCount;
  const placements: BenchPlacement[] = new Array<BenchPlacement>(effectiveCount);

  if (hasFlagship) {
    placements[flagshipIndex] = {
      index: flagshipIndex,
      x: 0,
      z: FLAGSHIP_Z,
      rotationY: 0,
      scale: FLAGSHIP_SCALE,
      isFlagship: true,
    };

    const others: number[] = [];
    for (let i = 0; i < effectiveCount; i += 1) {
      if (i !== flagshipIndex) others.push(i);
    }

    const k = others.length;
    if (k === 1) {
      const idx = others[0]!;
      placements[idx] = {
        index: idx,
        x: 0,
        z: ARC_CENTER_Z - ARC_RADIUS_WITH_FLAGSHIP,
        rotationY: 0,
        scale: 1,
        isFlagship: false,
      };
    } else if (k > 1) {
      const maxSpan = Math.min(1.22, 0.36 + (k - 1) * 0.09);
      for (let slot = 0; slot < k; slot += 1) {
        const idx = others[slot]!;
        const ratio = slot / (k - 1);
        const theta = -maxSpan + ratio * (maxSpan * 2);
        const x = Number((ARC_RADIUS_WITH_FLAGSHIP * Math.sin(theta)).toFixed(4));
        const z = Number((ARC_CENTER_Z - ARC_RADIUS_WITH_FLAGSHIP * Math.cos(theta)).toFixed(4));
        placements[idx] = {
          index: idx,
          x,
          z,
          rotationY: Number((-theta).toFixed(4)),
          scale: 1,
          isFlagship: false,
        };
      }
    }

    return placements;
  }

  // 대표 실험대가 없는 경우 전체를 반원 호에 균등 배치한다.
  if (effectiveCount === 1) {
    placements[0] = {
      index: 0,
      x: 0,
      z: ARC_CENTER_Z - ARC_RADIUS_WITHOUT_FLAGSHIP,
      rotationY: 0,
      scale: 1,
      isFlagship: false,
    };
    return placements;
  }

  const maxSpan = Math.min(1.25, 0.36 + (effectiveCount - 1) * 0.085);
  for (let slot = 0; slot < effectiveCount; slot += 1) {
    const ratio = slot / (effectiveCount - 1);
    const theta = -maxSpan + ratio * (maxSpan * 2);
    const x = Number((ARC_RADIUS_WITHOUT_FLAGSHIP * Math.sin(theta)).toFixed(4));
    const z = Number((ARC_CENTER_Z - ARC_RADIUS_WITHOUT_FLAGSHIP * Math.cos(theta)).toFixed(4));
    placements[slot] = {
      index: slot,
      x,
      z,
      rotationY: Number((-theta).toFixed(4)),
      scale: 1,
      isFlagship: false,
    };
  }

  return placements;
}

/**
 * Blender 방 모델(12×12m, 앞쪽 모서리가 +X·+Z)용 값.
 * 실험은 모델 안의 물체가 맡는다: 대표 실험은 원형 콘솔, 나머지는 아래 순서대로 배정한다.
 * 노드 이름은 `INT_<연구동>_<역할>`이고 아래 값은 역할(이름의 끝부분)이다. 예: INT_NET_Whiteboard
 */
export const MODEL_FLAGSHIP_NODE = "Console";
export const MODEL_BENCH_NODES = [
  "Researcher1",
  "Researcher2",
  "Researcher3",
  "Whiteboard",
  "Terminal",
  "AiNpc",
] as const;

export function isModelNode(nodeName: string, role: string): boolean {
  return nodeName.startsWith("INT_") && nodeName.endsWith(role);
}
export const MODEL_CAMERA = {
  /** 모델을 만들 때 쓴 참고 이미지 시점 */
  azimuth: Math.PI / 4,
  radius: 38.18,
  height: 18,
  lookAtY: 1,
  horizontalFov: 29.5,
  /** 이보다 넓은 화면에서는 세로 화각을 고정한다. 앞 모서리까지 여백을 두고 들어오는 값. */
  referenceAspect: 1.66,
  /** 모델은 ±25° 밖에서 보이는 면을 만들지 않았다. */
  yawLimit: (25 * Math.PI) / 180,
} as const;

const DEG = Math.PI / 180;

/** 실험대로 다가간 화면의 구도. 방 전체 시점에서 화각만 좁히고 물체 쪽을 본다. */
export const MODEL_FOCUS = {
  /** 방 전체 화각 대비 비율. 작은 물체도 주변이 함께 보이게 한다. */
  fovScale: 0.62,
  /** 시선을 방 가운데에서 물체 쪽으로 옮기는 정도 */
  pull: 0.7,
} as const;

/** 모델 방에서 가로 화각을 유지하는 세로 FOV. 좁은 화면에서도 방의 양 끝이 잘리지 않는다. */
export function modelCameraFov(aspect: number): number {
  const effective = Math.min(Math.max(aspect, 0.1), MODEL_CAMERA.referenceAspect);
  return (2 * Math.atan(Math.tan((MODEL_CAMERA.horizontalFov * DEG) / 2) / effective)) / DEG;
}

/**
 * 실험을 모델 물체에 배정한다. 대표 실험이 없으면 콘솔은 비워 두고,
 * 물체보다 실험이 많으면 남는 실험은 뺀다(화면 옆 목록에서는 모두 고를 수 있다).
 */
export function assignModelNodes<T extends { is_flagship?: boolean }>(
  benches: T[],
): { bench: T; node: string }[] {
  const flagship = benches.find((b) => b.is_flagship);
  const others = benches.filter((b) => b !== flagship).slice(0, MODEL_BENCH_NODES.length);
  return [
    ...(flagship ? [{ bench: flagship, node: MODEL_FLAGSHIP_NODE }] : []),
    ...others.map((bench, i) => ({ bench, node: MODEL_BENCH_NODES[i]! })),
  ];
}
