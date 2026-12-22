import { computed, shallowRef, watch } from "vue";
import { defineStore } from "pinia";

import { isSimulatorTypeKey } from "@/simulators";
import { isStateWithinByteLimit, type SimulatorState } from "@/simulators/simulatorState";
import { useAuthStore } from "@/stores/auth";
import { S27_HANDOFF_STORAGE_KEY } from "@/stores/experimentHandoffKey";

export { S27_HANDOFF_STORAGE_KEY };

export interface HandoffAttemptSummary {
  questionId: number;
  is_correct: boolean;
  answer: unknown;
  explanation: string;
  misconception: string | null;
}

export interface ExperimentResultHandoff {
  experimentSlug: string;
  attempts: HandoffAttemptSummary[];
  metrics: Record<string, number | string | undefined> | null;
}

export interface QuestionAttachmentHandoff {
  experimentSlug: string;
  simulatorState: SimulatorState | null;
}

/** 만들 때의 사용자 ID를 함께 둔다. 비로그인으로 만든 것은 `null`이다. */
interface Owned<T> {
  ownerId: number | null;
  payload: T;
}

function writeSessionAttachment({ ownerId, payload }: Owned<QuestionAttachmentHandoff>): void {
  try {
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.setItem(S27_HANDOFF_STORAGE_KEY, JSON.stringify({ ownerId, ...payload }));
    }
  } catch {
    // 스토리지 접근 불가 환경에서는 메모리 상태만 유지한다.
  }
}

function isValidSimulatorState(value: unknown): value is SimulatorState {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const type = (value as { type?: unknown }).type;
  if (typeof type !== "string" || (!isSimulatorTypeKey(type) && type !== "panel")) {
    return false;
  }
  return isStateWithinByteLimit(value);
}

function isOwnerId(value: unknown): value is number | null {
  return value === null || Number.isInteger(value);
}

/** 형식이 맞지 않으면 null. `ownerId`가 없는 예전 형식도 주인을 알 수 없으므로 버린다. */
function readSessionAttachment(): Owned<QuestionAttachmentHandoff> | null {
  try {
    if (typeof sessionStorage === "undefined") return null;
    const raw = sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (typeof parsed !== "object" || parsed === null) return null;

    const { ownerId, experimentSlug, simulatorState } = parsed as Record<string, unknown>;
    if (!isOwnerId(ownerId) || typeof experimentSlug !== "string") return null;
    if (simulatorState === null || simulatorState === undefined) {
      return { ownerId, payload: { experimentSlug, simulatorState: null } };
    }
    if (!isValidSimulatorState(simulatorState)) return null;
    return { ownerId, payload: { experimentSlug, simulatorState } };
  } catch {
    return null;
  }
}

function removeSessionAttachment(): void {
  try {
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.removeItem(S27_HANDOFF_STORAGE_KEY);
    }
  } catch {
    // 무시
  }
}

/**
 * S13 → S14(결과 전달, 메모리) 및 S13 → S27(시뮬레이터 상태 첨부, sessionStorage 1회 유지) 전달 저장소.
 *
 * 만든 사용자에게만 돌려준다. 로그아웃 버튼 없이 세션이 끝나도(만료, 비밀번호 재설정) 다음 사용자가 볼 수 없다.
 * 비로그인으로 만든 것은 로그인한 뒤에도 쓸 수 있고, 그때 로그인한 사용자의 것이 된다.
 */
export const useExperimentHandoffStore = defineStore("experimentHandoff", () => {
  const auth = useAuthStore();
  const ownedResult = shallowRef<Owned<ExperimentResultHandoff> | null>(null);
  const ownedAttachment = shallowRef<Owned<QuestionAttachmentHandoff> | null>(null);

  function own<T>(payload: T): Owned<T> {
    return { ownerId: auth.me?.id ?? null, payload };
  }

  function payloadForCurrentUser<T>(owned: Owned<T> | null): T | null {
    if (!owned) return null;
    const allowed = owned.ownerId === null || owned.ownerId === auth.me?.id;
    return allowed ? owned.payload : null;
  }

  const result = computed(() => payloadForCurrentUser(ownedResult.value));

  function setResult(payload: ExperimentResultHandoff): void {
    ownedResult.value = own(payload);
  }

  function clearResult(): void {
    ownedResult.value = null;
  }

  function setQuestionAttachment(payload: QuestionAttachmentHandoff): void {
    ownedAttachment.value = own(payload);
    writeSessionAttachment(ownedAttachment.value);
  }

  function take(): QuestionAttachmentHandoff | null {
    const owned = ownedAttachment.value ?? readSessionAttachment();
    ownedAttachment.value = null;
    removeSessionAttachment();
    return payloadForCurrentUser(owned);
  }

  // 로그인하면 주인 없는 것은 그 사용자의 것으로 바꾸고, 다른 사용자의 것은 버린다.
  // 바꿔 두지 않으면 비로그인 풀이를 이어받은 사용자가 로그아웃한 뒤 다음 사용자에게도 보인다.
  // 한 번에 여러 번 바뀌어도 놓치지 않게 바로(sync) 처리한다.
  watch(
    () => auth.me?.id,
    (userId) => {
      if (userId === undefined) return;

      const heldResult = ownedResult.value;
      if (heldResult?.ownerId === null) setResult(heldResult.payload);
      else if (heldResult && heldResult.ownerId !== userId) clearResult();

      const heldAttachment = ownedAttachment.value;
      if (heldAttachment?.ownerId === null) setQuestionAttachment(heldAttachment.payload);
      else if (heldAttachment && heldAttachment.ownerId !== userId) take();
    },
    { flush: "sync" },
  );

  return {
    result,
    setResult,
    clearResult,
    setQuestionAttachment,
    take,
  };
});
