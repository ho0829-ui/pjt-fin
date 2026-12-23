import { describe, expect, it } from "vitest";

import { ROOM_STAGE_COUNT, ROOM_STAGES, roomStageFor } from "./roomStageData";

describe("roomStageFor", () => {
  it("진도에 따라 늘고, 다 끝내야 마지막 물건이 들어온다", () => {
    expect([0, 0.01, 0.5, 0.99, 1].map(roomStageFor)).toEqual([0, 1, 4, 7, 8]);
    expect([-1, 2].map(roomStageFor)).toEqual([0, 8]);
  });

  it("실험 여섯 개를 하나씩 끝낼 때마다 새 물건이 들어온다", () => {
    expect([0, 1, 2, 3, 4, 5, 6].map((done) => roomStageFor(done / 6))).toEqual([
      0, 2, 3, 4, 5, 6, 8,
    ]);
  });

  it("네 연구동의 단계 수가 같다", () => {
    for (const stages of Object.values(ROOM_STAGES)) expect(stages).toHaveLength(ROOM_STAGE_COUNT);
  });
});
