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
  /** 화면 비율과 상관없이 지키는 가로 시야의 절반 탄젠트 (초점거리 2150px, 폭 1600px) */
  halfWidthTan: 800 / 2150,
} as const;

export function campusCameraFov(aspect: number): number {
  return (2 * Math.atan(CAMPUS_CAMERA.halfWidthTan / Math.max(aspect, 0.1)) * 180) / Math.PI;
}

/** 자동차가 도는 길: 도로 중심선 [x, z] (m) */
export const CAMPUS_ROADS: ReadonlyArray<ReadonlyArray<readonly [number, number]>> = [
  [
    [-61.7, 81.6],
    [0, 81.6],
    [61.7, 81.6],
    [74.3, 76.3],
    [75.4, 54.7],
    [76.3, 22.4],
    [76.9, -17.7],
    [71.9, -26.4],
    [45, -26.7],
    [33.9, -43.1],
    [20.6, -67.9],
    [9.1, -73.9],
    [-2.7, -70.7],
    [-14.6, -50.4],
    [-26.4, -31.1],
    [-37.6, -27],
    [-81.8, -27],
    [-93.7, -17.7],
    [-94.5, 22.4],
    [-92.7, 54.7],
    [-90.9, 76.3],
    [-82.8, 81.3],
  ],
  [
    [-91.6, -111.4],
    [0, -111.4],
    [72.1, -111.4],
    [80.2, -97.9],
    [76.5, -32],
    [76.3, 22.4],
    [74.7, 72.8],
    [65.4, 81.6],
    [0, 81.6],
    [-81.5, 81.6],
    [-91.2, 72.8],
    [-94.5, 22.4],
    [-94, -32],
    [-98.8, -97.9],
  ],
];
