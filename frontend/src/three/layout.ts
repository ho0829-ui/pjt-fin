import type { BenchPlacement } from "./types";

export const MAX_BENCH_SLOTS = 12;
export const FLAGSHIP_SCALE = 1.3;
export const MIN_BENCH_DISTANCE = 1.6;

const ARC_CENTER_Z = 3.0;
const ARC_RADIUS_WITH_FLAGSHIP = 6.8;
const ARC_RADIUS_WITHOUT_FLAGSHIP = 7.2;
const FLAGSHIP_Z = 0.4;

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
