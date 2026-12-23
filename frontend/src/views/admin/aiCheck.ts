import type { AiCheckItem, AiMode } from "@/api/admin";

export const CHECK_LABELS: Record<AiCheckItem["name"], string> = {
  config: "설정",
  connection: "연결",
  chat: "채팅",
  streaming: "스트리밍",
  embedding: "임베딩",
};

const OK_TEXT: Record<AiCheckItem["name"], string> = {
  config: "필요한 설정이 모두 있어요.",
  connection: "AI 서비스가 응답해요.",
  chat: "짧은 질문에 답했어요.",
  streaming: "답을 조금씩 이어서 보내요. 시간은 첫 글자까지예요.",
  embedding: "글을 숫자로 바꾼 결과의 크기가 맞아요.",
};

const REASON_TEXT: Record<string, string> = {
  auth: "AI 서비스가 키를 받아 주지 않았어요. 키가 맞는지 확인해 주세요.",
  model_not_found: "설정한 모델을 찾지 못했어요. 모델 이름을 확인해 주세요.",
  unsupported_parameter: "모델이 지원하지 않는 옵션을 보냈어요.",
  timeout: "제한 시간 안에 응답이 오지 않았어요.",
  upstream_error: "AI 서비스 쪽에서 오류가 났어요. 잠시 뒤 다시 점검해 주세요.",
  config_missing: "필요한 설정이 빠져 있어요.",
  dimension_mismatch: "결과의 크기가 저장된 검색 자료와 달라요. 모델 설정을 확인해 주세요.",
};

/** 점검 항목 하나의 설명. 모르는 실패는 서버가 준 설명(비밀값·주소 없음)을 그대로 쓴다. */
export function describeCheck(item: AiCheckItem, mode: AiMode): string {
  if (item.skipped) {
    return mode === "mock"
      ? "목업 모드에서는 확인하지 않아요."
      : "필요한 설정이 없어 확인하지 못했어요.";
  }
  if (item.ok) {
    return item.name === "embedding" && item.actual_dimensions
      ? `${OK_TEXT.embedding} (${item.actual_dimensions.toLocaleString("ko-KR")}차원)`
      : OK_TEXT[item.name];
  }
  if (
    item.reason === "dimension_mismatch" &&
    item.expected_dimensions != null &&
    item.actual_dimensions != null
  ) {
    return `결과의 크기가 달라요(필요 ${item.expected_dimensions}, 실제 ${item.actual_dimensions}). 모델 설정을 확인해 주세요.`;
  }
  return (item.reason && REASON_TEXT[item.reason]) || item.detail;
}

export function formatLatency(ms: number | null): string {
  if (ms === null) return "–";
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}초`;
}
