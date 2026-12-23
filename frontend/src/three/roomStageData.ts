import type { LabThemeKey } from "./types";

export interface RoomStage {
  /** 들어온 것을 알리는 이름 */
  label: string;
  /** 이 단계에 들어오는 이름 있는 물체(`INT_*`의 끝부분). 나머지 물건은 모델에 `STAGE{n}_*`로 나뉘어 있다. */
  nodes?: readonly string[];
  /** 이름 있는 물체 말고 `STAGE{n}_*` 물건도 있는지 */
  props?: boolean;
}

/**
 * 학습 진도에 따라 방에 들어오는 순서. 물건은 모델을 만들 때 단계별로 나누고 그림자도 단계별로 구웠으므로,
 * 순서를 바꾸려면 모델을 다시 구워야 한다.
 * 여기 없는 물체(벽·콘솔·로봇·단말기·책장)는 처음부터 있다.
 */
export const ROOM_STAGES: Record<LabThemeKey, readonly RoomStage[]> = {
  engine_room: [
    { label: "의자", props: true },
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "모니터 책상", props: true },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "서버랙", props: true },
    { label: "서버랙", props: true },
    { label: "연구원 두 명", nodes: ["Researcher2", "Researcher3"] },
    { label: "화분", props: true },
  ],
  harbor_post_office: [
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "택배 수레", props: true },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "서버랙", props: true },
    { label: "분류함 속 우편물", props: true },
    { label: "위성 안테나", props: true },
    { label: "컨테이너와 연구원", nodes: ["Researcher2", "Researcher3"], props: true },
    { label: "화분", props: true },
  ],
  archive_stacks: [
    { label: "책", props: true },
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "책", props: true },
    { label: "연구원과 책 수레", nodes: ["Researcher1"], props: true },
    { label: "책", props: true },
    { label: "저장 드럼", props: true },
    { label: "낮은 책장과 연구원", nodes: ["Researcher2", "Researcher3"], props: true },
    { label: "금고 문", props: true },
  ],
  locker_room: [
    { label: "화이트보드", nodes: ["Whiteboard"] },
    { label: "벤치", props: true },
    { label: "연구원", nodes: ["Researcher1"] },
    { label: "사물함", props: true },
    { label: "블록 더미", props: true },
    { label: "연결 리스트 블록", props: true },
    { label: "벽 그래프와 연구원", nodes: ["Researcher2", "Researcher3"], props: true },
    { label: "화분", props: true },
  ],
};

export const ROOM_STAGE_COUNT = 8;

/** 진도(0~1)에 맞는 단계. 조금이라도 진행했으면 1단계부터, 다 끝내야 마지막 단계다. */
export function roomStageFor(progress: number): number {
  const ratio = Math.min(1, Math.max(0, progress));
  if (ratio >= 1) return ROOM_STAGE_COUNT;
  return Math.min(ROOM_STAGE_COUNT - 1, Math.ceil(ratio * (ROOM_STAGE_COUNT - 1)));
}
