import type { ReactNode } from "react";

interface AiBudgetExceededProps {
  /** SSE `error` 이벤트의 `fallback_hint` (정적 힌트). 없으면 실험의 단계별 힌트로 안내 */
  hint?: string | null;
  /** 힌트가 없을 때 보여줄 버튼 (예: S13의 "힌트 보기") */
  action?: ReactNode;
  /** 바깥 여백. 패널 안에 넣을 때는 "p-0" */
  className?: string;
  /** 제목 태그. 전체 화면(E02)에서는 "h1" */
  titleAs?: "p" | "h1" | "h2" | "h3";
}

/** AI 일일 예산 초과(AI_BUDGET_EXCEEDED) → 정적 힌트로 대체 (06-ai.md §4, E02) */
export function AiBudgetExceeded({
  hint,
  action,
  className = "p-6",
  titleAs: Title = "p",
}: AiBudgetExceededProps) {
  return (
    <div role="status" className={`flex flex-col items-start gap-3 ${className}`}>
      <Title className="font-medium text-ink-strong">오늘 AI 사용 한도에 도달했어요</Title>
      {hint ? (
        <div className="w-full rounded-panel-sm border border-line bg-card p-4">
          <p className="mb-1 text-xs text-ink-subtle">대신 정적 힌트를 보여드려요</p>
          <p className="text-sm text-ink">{hint}</p>
        </div>
      ) : (
        <>
          <p className="text-sm text-ink-muted">
            실험의 단계별 힌트를 이용해 주세요. 내일 다시 질문할 수 있어요.
          </p>
          {action}
        </>
      )}
    </div>
  );
}
