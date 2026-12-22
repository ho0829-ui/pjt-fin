export interface MapSlotPosition {
  readonly x: number;
  readonly y: number;
}

/**
 * 지도 슬롯(`buildings.map_slot`) → 캠퍼스 풍경 위 핀 위치(%).
 * 기준: src/assets/campus/campus-day-v1.webp (16:9). 3D 장면의 기본 시점도 같다.
 * 핀은 건물을 가리지 않게 앞쪽 아래에 표지판처럼 둔다. 그림을 바꾸면 이 표만 다시 맞춘다.
 */
export const MAP_SLOTS: Readonly<Record<string, MapSlotPosition>> = {
  "lab-1": { x: 31.5, y: 34 }, // 운영체제 — 왼쪽 위
  "lab-2": { x: 68.5, y: 33.5 }, // 네트워크 — 오른쪽 위
  "lab-3": { x: 22.5, y: 83 }, // 데이터베이스 — 왼쪽 아래
  "lab-4": { x: 73.8, y: 83 }, // 자료구조 — 오른쪽 아래
  "lab-5": { x: 87, y: 24 }, // 컴퓨터구조 예정 부지 — 오른쪽 위 끝
  "facility-1": { x: 50, y: 43 }, // 관제실 — 가운데
  "facility-2": { x: 50, y: 78 }, // 대강당 — 가운데 아래 돔
  "facility-3": { x: 38.3, y: 58 }, // 내 연구실
  "facility-4": { x: 22.5, y: 54.5 }, // 도서관
  "facility-5": { x: 61, y: 58 }, // 라운지
  "facility-6": { x: 73.6, y: 54.5 }, // 학회장
  "facility-7": { x: 91, y: 56 }, // 모의 면접장 공사 부지 — 오른쪽 끝
};

export function getMapSlot(slot: string): MapSlotPosition | null {
  return Object.hasOwn(MAP_SLOTS, slot) ? (MAP_SLOTS[slot] ?? null) : null;
}
