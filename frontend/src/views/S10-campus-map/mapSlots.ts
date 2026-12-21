export interface MapSlotPosition {
  readonly x: number;
  readonly y: number;
}

/**
 * 지도 슬롯(`buildings.map_slot`) → 조감도 위 핀 위치(%).
 * 기준 이미지: src/assets/campus/aerial-v1.webp (1280×720, 16:9)
 * 이미지를 바꾸면 이 표만 다시 맞춘다.
 */
export const MAP_SLOTS: Readonly<Record<string, MapSlotPosition>> = {
  "lab-1": { x: 26.5, y: 21 }, // 운영체제 — 좌상단
  "lab-2": { x: 66.8, y: 21 }, // 네트워크 — 우상단
  "lab-3": { x: 20.7, y: 69 }, // 데이터베이스 — 좌하단
  "lab-4": { x: 70.7, y: 69 }, // 자료구조 — 우하단
  "lab-5": { x: 89, y: 24 }, // 컴퓨터구조 확장 예정 부지 — 북동쪽 잔디
  "facility-1": { x: 47, y: 28 }, // 관제실 — 중앙 북쪽
  "facility-2": { x: 44.5, y: 75 }, // 대강당 — 돔
  "facility-3": { x: 37, y: 45 }, // 내 연구실
  "facility-4": { x: 20.3, y: 46 }, // 도서관
  "facility-5": { x: 56, y: 46 }, // 라운지
  "facility-6": { x: 73, y: 46 }, // 학회장
  "facility-7": { x: 92, y: 62 }, // 모의 면접장 공사 부지 — 동쪽 끝
};

export function getMapSlot(slot: string): MapSlotPosition | null {
  return Object.hasOwn(MAP_SLOTS, slot) ? (MAP_SLOTS[slot] ?? null) : null;
}
