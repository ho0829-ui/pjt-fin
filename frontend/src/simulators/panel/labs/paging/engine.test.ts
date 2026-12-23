import { describe, expect, it } from "vitest";

import { countFaults, PAGING_POLICIES, requestPage, runPaging } from "./engine";

const BELADY = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5];
const faults = (policy: (typeof PAGING_POLICIES)[number], frames: number, refs = BELADY) =>
  countFaults(runPaging(refs, frames, policy));

describe("페이지 교체 엔진", () => {
  it("FIFO는 프레임을 3에서 4로 늘리면 폴트가 9에서 10으로 늘어난다(벨라디의 역설)", () => {
    expect(faults("FIFO", 3)).toBe(9);
    expect(faults("FIFO", 4)).toBe(10);
  });

  it("LRU와 최적은 같은 참조열에서 프레임을 늘리면 폴트가 줄어든다", () => {
    expect([faults("LRU", 3), faults("LRU", 4)]).toEqual([10, 8]);
    expect([faults("OPT", 3), faults("OPT", 4)]).toEqual([7, 6]);
  });

  it("교과서 참조열(3프레임)에서 FIFO 15, LRU 12, 최적 9다", () => {
    const refs = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1];
    expect(PAGING_POLICIES.map((policy) => faults(policy, 3, refs))).toEqual([15, 12, 9]);
  });

  it("자리가 꽉 찬 폴트는 비울 자리를 정해 줘야 처리한다", () => {
    expect(requestPage([1, 2, 3], 4, null)).toBeNull();
    expect(requestPage([1, 2, 3], 2, null)).toMatchObject({ hit: true, slot: 1 });
    expect(requestPage([1, 2, null], 4, null)).toMatchObject({ slot: 2, evicted: null });
    expect(requestPage([1, 2, 3], 4, 1)).toMatchObject({
      hit: false,
      evicted: 2,
      frames: [1, 4, 3],
    });
  });
});
