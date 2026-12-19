import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";

import { S27_HANDOFF_STORAGE_KEY, useExperimentHandoffStore } from "./experimentHandoff";

describe("experimentHandoff store", () => {
  beforeEach(() => {
    sessionStorage.clear();
    setActivePinia(createPinia());
  });

  it("S14용 제출 결과를 저장하고 읽고 비울 수 있다", () => {
    const store = useExperimentHandoffStore();
    expect(store.result).toBeNull();

    store.setResult({
      experimentSlug: "cpu-scheduling",
      attempts: [
        {
          questionId: 101,
          is_correct: true,
          answer: "RR",
          explanation: "호위 효과 때문이에요.",
          misconception: null,
        },
      ],
      metrics: { avg_wait: 4.0, avg_turnaround: 8.75, context_switches: 6 },
    });

    expect(store.result?.experimentSlug).toBe("cpu-scheduling");
    expect(store.result?.attempts).toHaveLength(1);
    expect(store.result?.metrics?.avg_wait).toBe(4.0);

    store.clearResult();
    expect(store.result).toBeNull();
  });

  it("S27용 상태를 take()로 꺼내면 메모리와 sessionStorage가 모두 비워진다", () => {
    const store = useExperimentHandoffStore();
    const state = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }),
      7,
    );

    store.setQuestionAttachment({
      experimentSlug: "cpu-scheduling",
      simulatorState: state,
    });
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).not.toBeNull();

    const taken = store.take();
    expect(taken).toEqual({
      experimentSlug: "cpu-scheduling",
      simulatorState: state,
    });
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
    expect(store.take()).toBeNull();
  });

  it("새로고침 이후 새 스토어 인스턴스에서도 sessionStorage에서 1회 복원한 뒤 지운다", () => {
    const store1 = useExperimentHandoffStore();
    const state = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "SJF" }),
      3,
    );
    store1.setQuestionAttachment({
      experimentSlug: "cpu-scheduling",
      simulatorState: state,
    });

    // 새 Pinia로 새로고침 시뮬레이션
    setActivePinia(createPinia());
    const store2 = useExperimentHandoffStore();

    const restored = store2.take();
    expect(restored).toEqual({
      experimentSlug: "cpu-scheduling",
      simulatorState: state,
    });
    expect(store2.take()).toBeNull();
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  });

  it("sessionStorage의 simulatorState.type이 미등록 키이거나 4096B를 초과하면 복원을 거부하고 비운다", () => {
    sessionStorage.setItem(
      S27_HANDOFF_STORAGE_KEY,
      JSON.stringify({
        experimentSlug: "cpu-scheduling",
        simulatorState: { type: "unknown_sim", t: 0, config: {} },
      }),
    );
    const store = useExperimentHandoffStore();
    expect(store.take()).toBeNull();
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();

    sessionStorage.setItem(
      S27_HANDOFF_STORAGE_KEY,
      JSON.stringify({
        experimentSlug: "cpu-scheduling",
        simulatorState: {
          type: "cpu_scheduler",
          t: 0,
          config: {},
          padding: "x".repeat(5000),
        },
      }),
    );
    expect(store.take()).toBeNull();
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  });
});
