import type { ReactNode } from "react";

interface ErrorStateProps {
  title?: string;
  description?: string;
  /** 04-api.md 공통 에러 코드 (예: NOT_FOUND). 사용자에게는 작게 표시 */
  code?: string;
  /** 서버 응답의 trace_id. 문의가 오면 서버 로그와 대조한다 (04-api.md) */
  traceId?: string;
  action?: ReactNode;
}

export function ErrorState({
  title = "문제가 생겼어요",
  description = "잠시 후 다시 시도해 주세요.",
  code,
  traceId,
  action,
}: ErrorStateProps) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 p-6">
      <p className="font-medium text-ink-strong">{title}</p>
      <p className="text-sm text-ink-muted">{description}</p>
      {(code || traceId) && (
        <p className="font-mono text-xs text-ink-subtle">
          {[code, traceId].filter(Boolean).join(" · ")}
        </p>
      )}
      {action}
    </div>
  );
}
