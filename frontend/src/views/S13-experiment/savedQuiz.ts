import { SIMULATOR_STATE_MAX_BYTES } from "@/simulators";
import { stateByteLength } from "@/simulators/simulatorState";

import type { ExperimentQuestion, SavedQuizAnswer } from "./quizTypes";

/**
 * 채점 전 답을 진행 저장(`last_state`)에 함께 싣고 꺼낸다.
 *
 * `last_state = { type, config, t, …, quiz: { v: 1, attempts, answers: [{ id, sig, answer, hint, ms }] } }`
 *
 * - `attempts`: 화면을 열 때 서버가 알려 준 채점 횟수. 이어서 할 때 값이 달라졌으면 그 사이에
 *   채점한 것이므로 답을 버린다(두 번 채점하지 않는다).
 * - `sig`: 문항 내용의 지문. 콘텐츠가 바뀐 문항의 답은 버린다.
 */
const SAVED_QUIZ_VERSION = 1;
const MAX_HINT_LEVEL = 3;

type StateRecord = Record<string, unknown>;

function isRecord(value: unknown): value is StateRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toCount(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.max(0, Math.trunc(value)) : 0;
}

/** 문항 내용의 짧은 지문(FNV-1a 32비트). 보기 순서만 바뀐 것은 같은 문항으로 본다. */
export function questionSignature(question: ExperimentQuestion): string {
  const text = JSON.stringify([
    question.key,
    question.kind,
    question.body,
    [...question.choices].sort(),
  ]);
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash = Math.imul(hash ^ text.charCodeAt(i), 0x01000193);
  }
  return (hash >>> 0).toString(36);
}

function isPossibleAnswer(
  question: ExperimentQuestion,
  answer: unknown,
): answer is SavedQuizAnswer["answer"] {
  if (question.kind === "ox") return typeof answer === "boolean";
  return typeof answer === "string" && question.choices.includes(answer);
}

export function withoutSavedQuiz(state: StateRecord): StateRecord {
  const rest = { ...state };
  delete rest.quiz;
  return rest;
}

/**
 * 저장할 상태에 답을 붙인다. 답이 없거나 붙이면 저장 한도를 넘을 때는 상태를 그대로 돌려준다
 * (시뮬레이터 상태가 먼저다. 이때 이어서 하면 ② 실험으로 가고 답은 다시 고른다).
 */
export function withSavedQuiz(
  state: StateRecord,
  questions: readonly ExperimentQuestion[],
  answers: Readonly<Record<number, SavedQuizAnswer>>,
  attempts: number,
): StateRecord {
  const items = questions.flatMap((question) => {
    const saved = answers[question.id];
    return saved
      ? [
          {
            id: question.id,
            sig: questionSignature(question),
            answer: saved.answer,
            hint: saved.hintLevel,
            ms: saved.elapsedMs,
          },
        ]
      : [];
  });
  if (items.length === 0) return state;
  const combined = { ...state, quiz: { v: SAVED_QUIZ_VERSION, attempts, answers: items } };
  return stateByteLength(combined) <= SIMULATOR_STATE_MAX_BYTES ? combined : state;
}

/** 저장된 답 가운데 지금도 그대로 쓸 수 있는 것만 문항 번호별로 돌려준다. */
export function readSavedQuiz(
  lastState: unknown,
  questions: readonly ExperimentQuestion[],
  attempts: number,
): Record<number, SavedQuizAnswer> {
  const quiz = isRecord(lastState) ? lastState.quiz : null;
  if (!isRecord(quiz) || quiz.v !== SAVED_QUIZ_VERSION || quiz.attempts !== attempts) return {};
  if (!Array.isArray(quiz.answers)) return {};

  const byId = new Map(questions.map((question) => [question.id, question]));
  const restored: Record<number, SavedQuizAnswer> = {};
  for (const item of quiz.answers as unknown[]) {
    if (!isRecord(item) || typeof item.id !== "number") continue;
    const question = byId.get(item.id);
    if (!question || item.sig !== questionSignature(question)) continue;
    if (!isPossibleAnswer(question, item.answer)) continue;
    restored[question.id] = {
      answer: item.answer,
      hintLevel: Math.min(MAX_HINT_LEVEL, toCount(item.hint)),
      elapsedMs: toCount(item.ms),
    };
  }
  return restored;
}
