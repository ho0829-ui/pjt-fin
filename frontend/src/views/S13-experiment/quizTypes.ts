import type { AdvisorQuestionItem } from "@/api/advisor";
import type { ApiError } from "@/api/errors";
import type {
  QuestionAttemptResult,
  QuestionHintResponse,
  QuestionPublicItem,
  QuizKind,
} from "@/api/experiments";

export interface ExperimentQuestion {
  id: number;
  key: string;
  kind: QuizKind;
  body: string;
  choices: string[];
}

export interface SavedQuizAnswer {
  answer: string | boolean;
  hintLevel: number;
  elapsedMs: number;
}

export interface AttemptState {
  status: "idle" | "submitting" | "succeeded" | "failed";
  result?: QuestionAttemptResult;
  error?: ApiError;
}

export interface QuestionHintState {
  hints: QuestionHintResponse[];
  maxViewedLevel: number;
  hasNext: boolean;
  loading: boolean;
  error: ApiError | null;
}

export interface SimulatorMetricsSummary {
  avg_wait?: number;
  avg_turnaround?: number;
  context_switches?: number;
  [key: string]: number | string | undefined;
}

export interface SubmittedAttemptRecord {
  questionId: number;
  result: QuestionAttemptResult;
}

export function normalizeQuestionList(
  items: readonly (QuestionPublicItem | AdvisorQuestionItem)[],
): ExperimentQuestion[] {
  return items.map((item) => ({
    id: item.id,
    key: item.key,
    kind: item.kind,
    body: item.body,
    choices: Array.isArray(item.choices)
      ? item.choices.filter((c): c is string => typeof c === "string")
      : [],
  }));
}

export function formatAnswerLabel(kind: QuizKind, answer: unknown): string {
  if (kind === "ox") {
    if (answer === true) return "O";
    if (answer === false) return "X";
  }
  return String(answer ?? "");
}
