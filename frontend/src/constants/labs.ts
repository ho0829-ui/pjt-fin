/** 열린 연구동 4개. 이름은 `content/_buildings.yaml`과 같게 유지한다(테스트로 검사). */
export interface LabInfo {
  slug: "os" | "network" | "db" | "ds";
  name: string;
  hint: string;
}

export const OPEN_LABS: readonly LabInfo[] = [
  { slug: "os", name: "운영체제 연구동", hint: "프로세스·스케줄링·메모리" },
  { slug: "network", name: "네트워크 연구동", hint: "TCP/IP·DNS·HTTP" },
  { slug: "db", name: "데이터베이스 연구동", hint: "인덱스·트랜잭션·쿼리" },
  { slug: "ds", name: "자료구조 연구동", hint: "해시·트리·그래프" },
];

export type LabSlug = LabInfo["slug"];
