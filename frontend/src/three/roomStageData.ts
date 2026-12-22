import type { LabThemeKey } from "./types";

/** 방 모델의 소품 묶음을 바닥 좌표로 가리킨다. 중심이 이 안에 있는 조각이 묶음에 들어간다. */
export interface RoomStageRegion {
  /** [x 최소, x 최대, z 최소, z 최대] */
  box: readonly [number, number, number, number];
  /** 이보다 큰 조각은 뺀다. 책장은 두고 책만 고를 때 쓴다. */
  maxSize?: number;
  /** 바닥에 누운 그림자를 얼마나 지울지(기본 1). 깔개처럼 지우면 안 되는 무늬에 닿으면 줄인다. */
  shadow?: number;
}

export interface RoomStage {
  /** 들어온 것을 알리는 이름 */
  label: string;
  regions?: readonly RoomStageRegion[];
  /** 방 모델의 물체 (`INT_*` 이름의 끝부분) */
  nodes?: readonly string[];
}

/**
 * 학습 진도에 따라 방에 들어오는 순서. 방마다 단계 수가 같다.
 * 여기 없는 물체(벽·콘솔·로봇·단말기·책장)는 처음부터 있다.
 */
export const ROOM_STAGES: Record<LabThemeKey, readonly RoomStage[]> = {
  engine_room: [
    { label: "의자", regions: [{ box: [-3.9, 2.3, -3.2, 3] }] },
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "모니터 책상", regions: [{ box: [-3.35, 0.6, -5.5, -3.4] }] },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "서버랙", regions: [{ box: [-6.1, -5, 1, 2.8] }] },
    { label: "서버랙", regions: [{ box: [-6.1, -4.25, -6.1, -4.5] }] },
    { label: "연구원 두 명", nodes: ["Researcher2", "Researcher3"] },
    {
      label: "화분",
      regions: [{ box: [-4.25, -3.35, -6.2, -4.8] }, { box: [3.5, 5.3, -6.2, -4.6] }],
    },
  ],
  harbor_post_office: [
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "택배 수레", regions: [{ box: [-3.7, -2.3, 2.1, 3.5] }] },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "서버랙", regions: [{ box: [-6.1, -5, 0.6, 3.05] }] },
    { label: "분류함 속 우편물", regions: [{ box: [-5.1, 0.1, -6.2, -5.4], maxSize: 0.6 }] },
    { label: "위성 안테나", regions: [{ box: [-5.2, -3.5, 3.05, 4.8] }] },
    {
      label: "컨테이너와 연구원",
      regions: [{ box: [3.5, 6.1, -2.2, 0.3] }],
      nodes: ["Researcher2", "Researcher3"],
    },
    {
      label: "화분",
      regions: [{ box: [-6.1, -5.12, -6.2, -4.7] }, { box: [3.7, 5.3, -6.2, -4.7] }],
    },
  ],
  // 의자는 둥근 깔개 위에 있어 처음부터 둔다.
  archive_stacks: [
    { label: "책", regions: [{ box: [-6.1, -5.5, -4.6, -1.85], maxSize: 0.6 }] },
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "책", regions: [{ box: [-6.1, -5.5, -1.85, 0.75], maxSize: 0.6 }] },
    {
      label: "연구원과 책 수레",
      regions: [{ box: [-4.1, -2.7, 1.8, 2.9] }],
      nodes: ["Researcher1"],
    },
    { label: "책", regions: [{ box: [-6.1, -5.5, 0.75, 3.5], maxSize: 0.6 }] },
    { label: "저장 드럼", regions: [{ box: [-5.3, -2.7, 3, 4.8] }] },
    {
      label: "낮은 책장과 연구원",
      regions: [{ box: [3.7, 5.8, -2.6, 0.8], shadow: 0.3 }],
      nodes: ["Researcher2", "Researcher3"],
    },
    {
      label: "금고 문",
      regions: [{ box: [1.9, 5.2, -6.2, -5.3] }, { box: [-6.1, -4.7, -6.2, -4.65] }],
    },
  ],
  locker_room: [
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "벤치", regions: [{ box: [-3.5, -0.9, -4.75, -3.9] }] },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "사물함", regions: [{ box: [-6.1, -5.05, 1.1, 3.25] }] },
    { label: "블록 더미", regions: [{ box: [-5.8, -3, 3.3, 4.8] }] },
    { label: "연결 리스트 블록", regions: [{ box: [4.7, 5.7, -3.3, 1.3] }] },
    {
      label: "벽 그래프와 연구원",
      regions: [{ box: [0.6, 4, -6.2, -5.6] }],
      nodes: ["Researcher2", "Researcher3"],
    },
    {
      label: "화분",
      regions: [{ box: [-6.1, -5.1, -6, -4.7] }, { box: [3.9, 5.4, -6.1, -4.7] }],
    },
  ],
};

export const ROOM_STAGE_COUNT = 8;

/** 진도(0~1)에 맞는 단계. 조금이라도 진행했으면 1단계부터, 다 끝내야 마지막 단계다. */
export function roomStageFor(progress: number): number {
  const ratio = Math.min(1, Math.max(0, progress));
  if (ratio >= 1) return ROOM_STAGE_COUNT;
  return Math.min(ROOM_STAGE_COUNT - 1, Math.ceil(ratio * (ROOM_STAGE_COUNT - 1)));
}
