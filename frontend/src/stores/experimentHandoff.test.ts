import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";
import { useAuthStore } from "@/stores/auth";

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
        ownerId: null,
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
        ownerId: null,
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

describe("experimentHandoff store — 주인 확인", () => {
  const RESULT = { experimentSlug: "cpu-scheduling", attempts: [], metrics: null };
  const ATTACHMENT = { experimentSlug: "cpu-scheduling", simulatorState: null };

  function login(id: number): void {
    useAuthStore().setSession({
      access_token: `token-${id}`,
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id,
        email: `user${id}@example.com`,
        nickname: `연구원${id}`,
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-01T00:00:00Z",
      },
    });
  }

  /** 로그아웃 버튼 없이 세션만 끝난 경우(만료, 비밀번호 재설정) */
  function expireSession(): void {
    useAuthStore().clear();
  }

  /** 새로고침: 메모리는 사라지고 sessionStorage만 남는다. */
  function reload(): void {
    setActivePinia(createPinia());
  }

  beforeEach(() => {
    sessionStorage.clear();
    setActivePinia(createPinia());
  });

  it("버튼 없이 세션이 끝난 뒤 다른 사용자가 로그인하면 결과와 첨부를 주지 않는다", () => {
    login(1);
    const store = useExperimentHandoffStore();
    store.setResult(RESULT);
    store.setQuestionAttachment(ATTACHMENT);

    expireSession();
    expect(store.result).toBeNull();

    login(2);
    expect(store.result).toBeNull();
    expect(store.take()).toBeNull();
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();

    // 버린 것이므로 원래 사용자가 돌아와도 되살아나지 않는다
    login(1);
    expect(store.result).toBeNull();
  });

  it("새로고침한 뒤 다른 사용자가 꺼내도 저장소의 첨부를 주지 않고 지운다", () => {
    login(1);
    useExperimentHandoffStore().setQuestionAttachment(ATTACHMENT);

    reload();
    login(2);
    expect(useExperimentHandoffStore().take()).toBeNull();
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  });

  it("세션이 끝났다가 같은 사용자가 다시 로그인하면 그대로 쓴다", () => {
    login(1);
    const store = useExperimentHandoffStore();
    store.setResult(RESULT);
    store.setQuestionAttachment(ATTACHMENT);

    expireSession();
    login(1);
    expect(store.result).toEqual(RESULT);
    expect(store.take()).toEqual(ATTACHMENT);
  });

  it("비로그인으로 만든 것은 로그인한 뒤에도 쓸 수 있다", () => {
    const store = useExperimentHandoffStore();
    store.setResult(RESULT);
    store.setQuestionAttachment(ATTACHMENT);
    expect(store.result).toEqual(RESULT);

    login(1);
    expect(store.result).toEqual(RESULT);
    expect(store.take()).toEqual(ATTACHMENT);
  });

  it("비로그인으로 만든 첨부는 새로고침(Google 로그인 이동)을 거쳐도 로그인한 뒤 쓸 수 있다", () => {
    useExperimentHandoffStore().setQuestionAttachment(ATTACHMENT);

    reload();
    login(1);
    expect(useExperimentHandoffStore().take()).toEqual(ATTACHMENT);
  });

  it("비로그인으로 만든 것을 로그인한 사용자가 이어받으면 그다음 사용자에게는 주지 않는다", () => {
    const store = useExperimentHandoffStore();
    store.setResult(RESULT);
    store.setQuestionAttachment(ATTACHMENT);
    login(1);
    expireSession();

    // 저장소에도 이어받은 사용자가 남아 새로고침 뒤에도 막는다
    const stored = sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)!;
    login(2);
    expect(store.result).toBeNull();
    expect(store.take()).toBeNull();

    sessionStorage.setItem(S27_HANDOFF_STORAGE_KEY, stored);
    reload();
    login(2);
    expect(useExperimentHandoffStore().take()).toBeNull();
  });

  it("주인 정보가 없는 예전 형식이나 잘못된 주인 값은 로그인 여부와 상관없이 버린다", () => {
    const store = useExperimentHandoffStore();
    const expectDiscarded = () => {
      for (const value of [ATTACHMENT, { ...ATTACHMENT, ownerId: "1" }]) {
        sessionStorage.setItem(S27_HANDOFF_STORAGE_KEY, JSON.stringify(value));
        expect(store.take()).toBeNull();
        expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
      }
    };

    expectDiscarded();
    login(1);
    expectDiscarded();
  });
});
