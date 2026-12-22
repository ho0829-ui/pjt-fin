/** 캠퍼스 모델 노드(`ZONE_*`)와 지도 슬롯(`buildings.map_slot`)의 짝 */
export const CAMPUS_ZONE_SLOTS: Readonly<Record<string, string>> = {
  "ZONE_os-lab": "lab-1",
  "ZONE_network-lab": "lab-2",
  "ZONE_db-lab": "lab-3",
  "ZONE_ds-lab": "lab-4",
  "ZONE_slot-expansion": "lab-5",
  "ZONE_control-center": "facility-1",
  "ZONE_grand-hall": "facility-2",
  "ZONE_my-lab": "facility-3",
  ZONE_library: "facility-4",
  ZONE_lounge: "facility-5",
  "ZONE_conference-hall": "facility-6",
  "ZONE_slot-construction": "facility-7",
};

/**
 * 지도 기본 시점. 배경 그림(`assets/campus/campus-*-v1.webp`)을 이 시점에서 뽑았으므로
 * 바꾸면 그림과 `mapSlots.ts`의 핀 위치도 함께 다시 맞춰야 한다.
 */
export const CAMPUS_CAMERA = {
  position: [0, 200, 263],
  target: [0, 0, -0.5],
  /** 16:9 기준 구도의 가로 시야 절반 탄젠트 (초점거리 2150px, 폭 1600px) */
  halfWidthTan: 800 / 2150,
} as const;

/** 핀 위치와 건물 배치를 맞춘 기준 구도의 비율 */
export const CAMPUS_CORE_ASPECT = 16 / 9;

/**
 * 기준 구도(16:9)가 늘 화면 안에 다 들어오게 한다.
 * 화면이 더 넓거나 길면 잘라 내지 않고 주변 시가지가 더 보인다.
 */
export function campusCameraFov(aspect: number): number {
  const base = Math.min(Math.max(aspect, 0.1), CAMPUS_CORE_ASPECT);
  return (2 * Math.atan(CAMPUS_CAMERA.halfWidthTan / base) * 180) / Math.PI;
}

/**
 * 도로 격자(m). 모델(`campus.py`)의 도로와 같은 값이며 폭은 8m다.
 * z가 작을수록 화면 위쪽이다. 끝(`CITY`)은 어떤 화면 비율에서도 보이지 않는 맵 바깥이다.
 */
export const CAMPUS_ROAD_GRID = {
  xs: [-155, -95, 78, 132],
  zs: { north: -110.5, middle: -25.5, side: 27.5, south: 81.5 },
  city: { minX: -340, maxX: 340, minZ: -410, maxZ: 145 },
  /** 가운데 가로 도로가 관제실 뒤로 돌아가는 V자 구간 (왼쪽 → 오른쪽). 양쪽 건물 벽과 나란하다 */
  plazaBend: [
    [-40, -25.5],
    [-38.52, -25.58],
    [-37.05, -25.81],
    [-35.62, -26.2],
    [-34.24, -26.74],
    [-32.92, -27.42],
    [-31.68, -28.24],
    [-30.54, -29.18],
    [-29.5, -30.24],
    [-8.8, -53.72],
    [-6.95, -55.42],
    [-4.8, -56.69],
    [-2.42, -57.49],
    [0.07, -57.78],
    [2.56, -57.55],
    [4.95, -56.8],
    [7.14, -55.58],
    [9.02, -53.92],
    [31.09, -30.01],
    [32.12, -29],
    [33.26, -28.1],
    [34.47, -27.32],
    [35.76, -26.68],
    [37.12, -26.17],
    [38.51, -25.8],
    [39.94, -25.57],
    [41.38, -25.5],
  ],
} as const;
