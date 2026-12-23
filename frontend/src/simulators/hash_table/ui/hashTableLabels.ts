import type { HashTableConfig } from "../engine";

/** 화면과 상태 요약(simulatorState.ts)이 함께 쓴다. 조교 화면도 받는 코드라 엔진은 타입만 가져온다 */
export const HASH_LABELS: Record<HashTableConfig["hash"], string> = {
  mod: "나머지 (mod)",
  multiplicative: "곱셈 (multiplicative)",
  bad: "항상 0번 (bad)",
};

export const COLLISION_LABELS: Record<HashTableConfig["collision"], string> = {
  chaining: "체이닝",
  linear_probing: "선형 탐사",
};
