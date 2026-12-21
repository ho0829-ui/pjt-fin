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
