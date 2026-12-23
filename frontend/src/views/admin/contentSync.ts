import type { ContentSyncStatus } from "@/api/admin";

export const POLL_INTERVAL_MS = 3000;
/** 이보다 오래 걸리면 다시 읽기를 멈추고 작업 서버를 확인하라고 알린다. */
export const POLL_LIMIT_MS = 5 * 60_000;

/** 서버의 결과 값(ok·invalid·conflict)과 화면 이름 */
const SYNC_STATUS: Record<string, { label: string; tag: string }> = {
  ok: { label: "성공", tag: "tag--good" },
  invalid: { label: "콘텐츠 오류", tag: "tag--bad" },
  conflict: { label: "충돌", tag: "tag--bad" },
};

/** 글은 저장했지만 이어서 검색 자료를 만들다 실패한 결과. 서버는 `ok`와 실패 기록을 함께 준다. */
const PARTIAL = { label: "일부 실패", tag: "tag--bad" };

/** 최근 결과에 붙일 이름표 */
export function lastResultTag(status: ContentSyncStatus): { label: string; tag: string } | null {
  const last = status.last_result;
  if (!last) return null;
  if (last.status === "ok" && status.recent_failures.some((f) => f.message_id === last.message_id))
    return PARTIAL;
  return SYNC_STATUS[last.status] ?? { label: last.status, tag: "" };
}

/** 실패 기록의 영어 문구를 읽는 말로 바꾼다. 모르는 오류는 내부 문구를 그대로 내보이지 않는다. */
export function describeFailure(reason: string): string {
  const match = /^(invalid|conflict): errors=(\d+)$/.exec(reason);
  if (match?.[1] === "invalid") {
    return `콘텐츠 파일에 오류가 ${match[2]}개 있어 반영하지 않았어요.`;
  }
  if (match) return `이미 있는 데이터와 ${match[2]}곳이 부딪혀 반영하지 않았어요.`;
  return "작업이 중간에 실패했어요. 자세한 이유는 작업 서버 로그에 있어요.";
}

/** 기다리던 동기화가 끝난 뒤 보일 한 줄. 내가 시작한 것이 아니면 `messageId`는 null이다. */
export function describeOutcome(status: ContentSyncStatus, messageId: string | null): string {
  const last = status.last_result;
  if (messageId === null) return "기다리던 동기화가 끝났어요.";
  const mine = last?.message_id === messageId ? last : null;
  const failure = status.recent_failures.find((f) => f.message_id === messageId);
  if (failure) {
    // 글을 먼저 저장하고 검색 자료를 만든다. 앞만 성공했으면 그렇게 알린다.
    return mine?.status === "ok"
      ? "글과 퀴즈는 반영했지만 검색 자료를 만들지 못했어요. 다시 동기화해 주세요."
      : `동기화하지 못했어요. ${describeFailure(failure.reason)}`;
  }
  if (!mine) return "작업은 끝났지만 결과를 찾지 못했어요. 최근 결과를 확인해 주세요.";
  if (mine.status !== "ok") return "콘텐츠에 문제가 있어 반영하지 않았어요.";
  return mine.total_changes === 0
    ? "동기화가 끝났어요. 글과 퀴즈는 바뀐 내용이 없어요."
    : `동기화가 끝났어요. ${mine.total_changes}개를 반영했어요.`;
}
