import { describe, expect, it } from "vitest";

import { SIMULATOR_STATE_MAX_BYTES } from "@/simulators";

import type { ExperimentQuestion } from "./quizTypes";
import { questionSignature, readSavedQuiz, withoutSavedQuiz, withSavedQuiz } from "./savedQuiz";

const CHOICE: ExperimentQuestion = {
  id: 1,
  key: "q1",
  kind: "choice",
  body: "평균 대기 시간이 가장 짧은 것은?",
  choices: ["FCFS", "SJF"],
};
const OX: ExperimentQuestion = { id: 2, key: "q2", kind: "ox", body: "맞을까?", choices: [] };
const QUESTIONS = [CHOICE, OX];
const ANSWERS = {
  1: { answer: "SJF", hintLevel: 1, elapsedMs: 1200 },
  2: { answer: false, hintLevel: 0, elapsedMs: 300 },
};
const STATE = { type: "cpu_scheduler", t: 3 };
const saved = () => withSavedQuiz(STATE, QUESTIONS, ANSWERS, 0);

describe("savedQuiz", () => {
  it("저장한 답을 그대로 되살리고, 조작 상태는 건드리지 않는다", () => {
    const state = JSON.parse(JSON.stringify(saved())) as Record<string, unknown>;
    expect(state).toMatchObject(STATE);
    expect(readSavedQuiz(state, QUESTIONS, 0)).toEqual(ANSWERS);
    expect(withoutSavedQuiz(state)).toEqual(STATE);
  });

  it("답이 없으면 상태에 아무것도 붙이지 않고, 예전에 저장된 값은 답이 없는 것으로 읽는다", () => {
    expect(withSavedQuiz(STATE, QUESTIONS, {}, 0)).toBe(STATE);
    expect(readSavedQuiz(STATE, QUESTIONS, 0)).toEqual({});
    expect(readSavedQuiz(null, QUESTIONS, 0)).toEqual({});
  });

  it("저장한 뒤 채점한 기록이 있으면 답을 모두 버린다", () => {
    expect(readSavedQuiz(saved(), QUESTIONS, 1)).toEqual({});
  });

  it("없어진 문항·바뀐 문항·없어진 보기의 답만 버린다", () => {
    expect(readSavedQuiz(saved(), [OX], 0)).toEqual({ 2: ANSWERS[2] });
    expect(readSavedQuiz(saved(), [{ ...CHOICE, body: "다른 질문" }, OX], 0)).toEqual({
      2: ANSWERS[2],
    });
    expect(readSavedQuiz(saved(), [{ ...CHOICE, choices: ["FCFS", "RR"] }, OX], 0)).toEqual({
      2: ANSWERS[2],
    });
    // 보기 순서만 바뀐 것은 같은 문항이다
    expect(readSavedQuiz(saved(), [{ ...CHOICE, choices: ["SJF", "FCFS"] }], 0)).toEqual({
      1: ANSWERS[1],
    });
  });

  it("모양이 깨진 값은 버리고 숫자는 쓸 수 있는 범위로 맞춘다", () => {
    const read = (quiz: unknown) => readSavedQuiz({ ...STATE, quiz }, QUESTIONS, 0);
    const item = (question: ExperimentQuestion, answer: unknown, rest = {}) => ({
      id: question.id,
      sig: questionSignature(question),
      answer,
      ...rest,
    });
    for (const quiz of [null, [], "x", { v: 2, attempts: 0, answers: [] }, { v: 1, attempts: 0 }]) {
      expect(read(quiz)).toEqual({});
    }
    expect(
      read({ v: 1, attempts: 0, answers: [null, item(CHOICE, "없는 보기"), item(OX, "O")] }),
    ).toEqual({});
    expect(
      read({ v: 1, attempts: 0, answers: [item(OX, true, { hint: 9, ms: -5 }), { id: 1 }] }),
    ).toEqual({ 2: { answer: true, hintLevel: 3, elapsedMs: 0 } });
  });

  it("답을 붙여 저장 한도를 넘으면 조작 상태만 남긴다", () => {
    const big = { ...STATE, pad: "x".repeat(SIMULATOR_STATE_MAX_BYTES - 100) };
    expect(withSavedQuiz(big, QUESTIONS, ANSWERS, 0)).toBe(big);
  });
});
