import { describe, expect, it } from "vitest";

import { ROOM_STAGE_COUNT, ROOM_STAGES, roomStageFor } from "@/three/roomStageData";

import { learningProgress } from "./learningProgress";

const base = {
  introRatio: 0,
  questionCount: 3,
  answeredCount: 0,
  maxStep: 1,
  completedBefore: false,
};

describe("learningProgress", () => {
  it("설명 30%·퀴즈 50%·조작 20%로 세고, 결과를 봐야 1이 된다", () => {
    expect(learningProgress(base)).toBe(0);
    expect(learningProgress({ ...base, introRatio: 1 })).toBeCloseTo(0.3);
    expect(learningProgress({ ...base, introRatio: 1, answeredCount: 3 })).toBeCloseTo(0.8);
    const beforeResult = { ...base, introRatio: 1, answeredCount: 3, maxStep: 3 };
    expect(learningProgress(beforeResult)).toBe(0.99);
    expect(learningProgress({ ...beforeResult, maxStep: 4 })).toBe(1);
    expect(learningProgress({ ...base, completedBefore: true })).toBe(1);
  });

  it("퀴즈가 없으면 설명과 조작으로만 센다", () => {
    expect(learningProgress({ ...base, questionCount: 0, introRatio: 1 })).toBeCloseTo(0.6);
  });
});

describe("roomStageFor", () => {
  it("진도에 따라 늘고, 다 끝내야 마지막 물건이 들어온다", () => {
    expect([0, 0.01, 0.5, 0.99, 1].map(roomStageFor)).toEqual([0, 1, 4, 7, 8]);
    expect([-1, 2].map(roomStageFor)).toEqual([0, 8]);
  });

  it("네 연구동의 단계 수가 같다", () => {
    for (const stages of Object.values(ROOM_STAGES)) expect(stages).toHaveLength(ROOM_STAGE_COUNT);
  });
});
