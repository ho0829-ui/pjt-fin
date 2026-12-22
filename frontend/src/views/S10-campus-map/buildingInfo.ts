import type { CampusMapBuilding } from "@/api/campus";

/** 건물에서 무엇을 할 수 있는지 한 문장으로 알려 준다. */
const DESCRIPTIONS: Readonly<Record<string, string>> = {
  os: "프로세스, 메모리, 파일 시스템이 어떻게 돌아가는지 직접 조작하며 배워요.",
  network: "주소를 입력하면 벌어지는 일부터 TCP, DNS, HTTP까지 따라가 봐요.",
  db: "인덱스, 트랜잭션, 조인이 빨라지고 느려지는 순간을 비교해요.",
  ds: "해시 테이블, 트리, 힙에 데이터를 넣으며 차이를 눈으로 봐요.",
  "control-room": "서비스 서버의 응답 시간과 캐시 효과를 그래프로 지켜봐요.",
  hall: "여럿이 함께 푸는 실시간 CS 퀴즈, 골든벨이 열리는 곳이에요.",
  "my-lab": "내 진행도와 풀이 기록, 쓴 글을 한곳에서 확인해요.",
  library: "CS 개념과 문서, 강의 영상을 찾아봐요.",
  lounge: "실험하다 막힌 점을 묻고 다른 연구원과 이야기해요.",
  conference: "다른 연구원이 만든 실험 설정을 구경하고 실행해요.",
};

export function buildingDescription(building: CampusMapBuilding): string {
  if (building.status === "construction") return "지금 짓고 있어요. 곧 문을 열어요.";
  if (building.status === "planned") return "앞으로 문을 열 자리예요.";
  return (
    DESCRIPTIONS[building.slug] ??
    (building.kind === "lab" ? "실험으로 CS 개념을 배우는 연구동이에요." : "캠퍼스 시설이에요.")
  );
}
