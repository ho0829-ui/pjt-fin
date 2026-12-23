/** 화면과 상태 요약(simulatorState.ts)이 함께 쓴다. 조교 화면도 받는 코드라 엔진은 타입만 가져온다 */
export const INDEX_OPTIONS = [
  { value: "none", label: "인덱스 없음" },
  { value: "btree", label: "B+트리" },
] as const;
export const QUERY_OPTIONS = [
  { value: "point", label: "한 건 조회" },
  { value: "range", label: "범위 조회" },
] as const;
