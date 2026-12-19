import type { MyAttemptItem, QuestionPublicItem } from "@/api/experiments";

const POSITIVE_ASSIGNMENT_ID_RE = /^[1-9]\d{0,9}$/;

export function parsePositiveIntQuery(raw: unknown): number | null {
  const text = Array.isArray(raw) ? raw[0] : raw;
  if (typeof text !== "string" || !POSITIVE_ASSIGNMENT_ID_RE.test(text)) return null;
  return Number(text);
}

function compareAttemptRecency(a: MyAttemptItem, b: MyAttemptItem): number {
  const timeA = Date.parse(a.created_at);
  const timeB = Date.parse(b.created_at);
  if (Number.isFinite(timeA) && Number.isFinite(timeB) && timeA !== timeB) {
    return timeA - timeB;
  }
  if (a.created_at !== b.created_at) {
    return a.created_at.localeCompare(b.created_at);
  }
  return a.id - b.id;
}

/**
 * 전체 풀이 중 created_at이 가장 늦은 단 하나의 풀이를 반환한다.
 */
export function getMostRecentAttempt(attempts: MyAttemptItem[]): MyAttemptItem | null {
  let latest: MyAttemptItem | null = null;
  for (const item of attempts) {
    if (!latest || compareAttemptRecency(item, latest) > 0) {
      latest = item;
    }
  }
  return latest;
}

/**
 * 문제별 created_at이 가장 늦은 풀이 1개만 추린다.
 */
export function selectLatestAttemptsByQuestion(attempts: MyAttemptItem[]): MyAttemptItem[] {
  const latestByQuestion = new Map<number, MyAttemptItem>();
  const order: number[] = [];

  for (const item of attempts) {
    const existing = latestByQuestion.get(item.question_id);
    if (!existing) {
      latestByQuestion.set(item.question_id, item);
      order.push(item.question_id);
    } else if (compareAttemptRecency(item, existing) > 0) {
      latestByQuestion.set(item.question_id, item);
    }
  }

  return order
    .map((questionId) => latestByQuestion.get(questionId))
    .filter((item): item is MyAttemptItem => item !== undefined);
}

/**
 * 선택형·OX·예측형 답안을 일반 텍스트로 변환한다 (v-html 금지).
 */
export function formatAttemptAnswer(
  answer: unknown,
  question?: Pick<QuestionPublicItem, "kind" | "choices"> | null,
): string {
  if (answer === null || answer === undefined) return "—";

  const kind = question?.kind;
  if (kind === "ox" || typeof answer === "boolean") {
    if (answer === true || answer === "true" || answer === "O" || answer === "o") return "O";
    if (answer === false || answer === "false" || answer === "X" || answer === "x") return "X";
  }

  if (kind === "choice" && Array.isArray(question?.choices)) {
    if (
      typeof answer === "number" &&
      Number.isInteger(answer) &&
      answer >= 0 &&
      answer < question.choices.length
    ) {
      return question.choices[answer] ?? String(answer);
    }
    if (typeof answer === "string") {
      return answer;
    }
  }

  if (typeof answer === "string" || typeof answer === "number") {
    return String(answer);
  }

  try {
    return JSON.stringify(answer);
  } catch {
    return String(answer);
  }
}
