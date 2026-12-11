import type { components } from "@/api/ai";

type AiMode = components["schemas"]["AiMode"];

/** `/ai/v1/me/usage`의 `ai_mode`가 mock이면 "목업 응답" 배지 (06-ai.md §0). live면 그리지 않는다 */
export function AiModeBadge({ mode }: { mode: AiMode }) {
  if (mode !== "mock") return null;
  return (
    <span
      className="inline-flex items-center rounded-full border border-line px-2 py-0.5 font-mono text-xs text-ink-muted"
      title="GMS 연결 전이라 실제 모델 대신 정해진 답을 보여줘요"
    >
      목업 응답
    </span>
  );
}
