export interface LearningProgressInput {
  /** 처음 연 장 말고 더 넘겨 본 설명의 비율(0~1) */
  introRatio: number;
  questionCount: number;
  answeredCount: number;
  /** 가 본 가장 먼 단계 */
  maxStep: number;
  /** 전에 이 실험을 끝냈다 */
  completedBefore: boolean;
}

const WEIGHTS = { intro: 0.3, quiz: 0.5, operate: 0.2 } as const;

/**
 * 이 실험의 학습 진도(0~1). 설명 읽기 30%, 예측 퀴즈 풀기 50%, 직접 조작 20%로 세고,
 * 결과까지 봐야 1이 된다. 퀴즈가 없는 실험은 나머지 비율로 나눈다.
 */
export function learningProgress(input: LearningProgressInput): number {
  if (input.completedBefore || input.maxStep >= 4) return 1;
  const quiz = input.questionCount > 0 ? WEIGHTS.quiz : 0;
  const done =
    WEIGHTS.intro * input.introRatio +
    (quiz && (quiz * input.answeredCount) / input.questionCount) +
    (input.maxStep >= 3 ? WEIGHTS.operate : 0);
  return Math.min(0.99, done / (WEIGHTS.intro + quiz + WEIGHTS.operate));
}
