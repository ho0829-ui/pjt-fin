import { ref } from "vue";
import { defineStore } from "pinia";

import { isSimulatorTypeKey } from "@/simulators";
import { isStateWithinByteLimit, type SimulatorState } from "@/simulators/simulatorState";

export const S27_HANDOFF_STORAGE_KEY = "cs-campus:experiment-handoff:s27";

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

function writeSessionAttachment(payload: QuestionAttachmentHandoff): void {
  try {
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.setItem(S27_HANDOFF_STORAGE_KEY, JSON.stringify(payload));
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

function readSessionAttachment(): QuestionAttachmentHandoff | null {
  try {
    if (typeof sessionStorage === "undefined") return null;
    const raw = sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      typeof (parsed as { experimentSlug?: unknown }).experimentSlug === "string"
    ) {
      const candidate = parsed as { experimentSlug: string; simulatorState?: unknown };
      if (candidate.simulatorState === null || candidate.simulatorState === undefined) {
        return { experimentSlug: candidate.experimentSlug, simulatorState: null };
      }
      if (!isValidSimulatorState(candidate.simulatorState)) {
        return null;
      }
      return {
        experimentSlug: candidate.experimentSlug,
        simulatorState: candidate.simulatorState,
      };
    }
    return null;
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
 */
export const useExperimentHandoffStore = defineStore("experimentHandoff", () => {
  const result = ref<ExperimentResultHandoff | null>(null);
  const questionAttachment = ref<QuestionAttachmentHandoff | null>(null);

  function setResult(payload: ExperimentResultHandoff): void {
    result.value = payload;
  }

  function clearResult(): void {
    result.value = null;
  }

  function setQuestionAttachment(payload: QuestionAttachmentHandoff): void {
    questionAttachment.value = payload;
    writeSessionAttachment(payload);
  }

  function take(): QuestionAttachmentHandoff | null {
    const value = questionAttachment.value ?? readSessionAttachment();
    questionAttachment.value = null;
    removeSessionAttachment();
    return value;
  }

  return {
    result,
    setResult,
    clearResult,
    setQuestionAttachment,
    take,
  };
});
