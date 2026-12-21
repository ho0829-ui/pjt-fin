/**
 * S22·S26·S27 라운지 화면이 함께 쓰는 표시·파싱 도구.
 */
import { fieldErrors, type ApiError } from "@/api/errors";
import { isSimulatorTypeKey } from "@/simulators";
import { formatSimulatorStateSummary, type SimulatorState } from "@/simulators/simulatorState";

/** backend/apps/lounge/models.py 길이 상한과 같다(검증 원천은 서버). */
export const POST_TITLE_MAX_LENGTH = 100;
export const POST_BODY_MAX_LENGTH = 10_000;
export const COMMENT_BODY_MAX_LENGTH = 2_000;

/** 저장·API 시각(UTC ISO)을 브라우저 시간대와 무관하게 KST로 보여 준다. */
const KST_DATETIME_FORMATTER = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function formatKstDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return KST_DATETIME_FORMATTER.format(date);
}

/** 서버가 "수정됨"을 따로 주지 않으므로 작성 뒤 1분 넘게 지나 바뀐 경우만 수정됨으로 본다. */
export function isEdited(createdAt: string, updatedAt: string): boolean {
  const created = Date.parse(createdAt);
  const updated = Date.parse(updatedAt);
  if (Number.isNaN(created) || Number.isNaN(updated)) return false;
  return updated - created > 60_000;
}

/** `/lounge/posts/:id`의 id. 양의 정수가 아니면 null. */
export function parsePostId(raw: unknown): number | null {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (typeof value !== "string" || !/^[1-9]\d{0,17}$/.test(value)) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) ? id : null;
}

export function firstQueryValue(raw: unknown): string | null {
  const value = Array.isArray(raw) ? raw[0] : raw;
  return typeof value === "string" ? value : null;
}

const SIMULATOR_TYPE_LABELS: Record<string, string> = {
  cpu_scheduler: "CPU 스케줄링",
  url_journey: "URL 여정",
  db_index: "DB 인덱스",
  hash_table: "해시 테이블",
  panel: "단계 카드",
  cache_toggle: "캐시 토글",
};

/** 실험 slug(`cpu-scheduling`)만 링크로 만든다. */
const EXPERIMENT_SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

/**
 * 글에 첨부한 시뮬레이터 상태 안에 함께 싣는 실험 slug 키.
 * 11-experiment-types.md 공통 규칙의 `...타입별 진행 상태` 자리에 넣는다(서버는 추가 키를 허용).
 */
export const ATTACHED_EXPERIMENT_SLUG_KEY = "experiment_slug";

export function isExperimentSlug(value: unknown): value is string {
  return typeof value === "string" && value.length <= 100 && EXPERIMENT_SLUG_RE.test(value);
}

/**
 * 첨부 요약·타입 이름의 최대 글자 수. 서버는 `config` 안 값의 길이를 검사하지 않으므로
 * API로 직접 만든 긴 값이 레이아웃을 밀어내지 않게 자른다.
 */
export const SIMULATOR_SUMMARY_MAX_LENGTH = 80;

/** 최대 길이를 넘으면 끝을 "…"로 바꿔 `max` 글자에 맞춘다(코드 포인트 기준). */
export function truncateText(text: string, max: number): string {
  const chars = Array.from(text);
  if (chars.length <= max) return text;
  return `${chars.slice(0, Math.max(0, max - 1)).join("")}…`;
}

export interface SimulatorAttachmentSummary {
  typeKey: string;
  typeLabel: string;
  /** 한 줄 요약. 형식이 맞지 않으면 빈 문자열 */
  summary: string;
  experimentSlug: string | null;
}

/**
 * 서버가 돌려준(또는 S13이 넘긴) 시뮬레이터 상태를 미리보기용으로 요약한다.
 * 다른 클라이언트가 만든 상태일 수 있으므로 형식이 어긋나도 예외 없이 처리한다.
 */
export function summarizeSimulatorState(raw: unknown): SimulatorAttachmentSummary | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const record = raw as Record<string, unknown>;
  const typeKey = record.type;
  if (typeof typeKey !== "string" || typeKey === "") return null;

  let summary = "";
  if (isSimulatorTypeKey(typeKey) || typeKey === "panel") {
    try {
      const text = formatSimulatorStateSummary(raw as SimulatorState);
      summary = typeof text === "string" && !text.includes("undefined") ? text : "";
    } catch {
      summary = "";
    }
  }

  const slug = record[ATTACHED_EXPERIMENT_SLUG_KEY];
  return {
    typeKey,
    typeLabel: truncateText(
      SIMULATOR_TYPE_LABELS[typeKey] ?? typeKey,
      SIMULATOR_SUMMARY_MAX_LENGTH,
    ),
    summary: truncateText(summary, SIMULATOR_SUMMARY_MAX_LENGTH),
    experimentSlug: isExperimentSlug(slug) ? slug : null,
  };
}

/** 쓰기 동작(글·댓글·좋아요·채택) 실패를 한 줄 안내로 바꾼다. */
export function describeWriteError(error: ApiError): string {
  switch (error.code) {
    case "RATE_LIMITED":
      return error.retryAfter != null
        ? `글·댓글을 짧은 시간에 너무 많이 썼어요. ${error.retryAfter}초 뒤 다시 시도해 주세요.`
        : "글·댓글을 짧은 시간에 너무 많이 썼어요. 잠시 뒤 다시 시도해 주세요.";
    case "AUTH_REQUIRED":
    case "AUTH_TOKEN_EXPIRED":
      return "로그인이 필요해요. 다시 로그인해 주세요.";
    case "EMAIL_NOT_VERIFIED":
      return "이메일 인증을 마쳐야 할 수 있어요.";
    case "NOT_FOUND":
      return "글이나 댓글이 삭제됐거나 찾을 수 없어요.";
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 네트워크를 확인한 뒤 다시 시도해 주세요.";
    case "VALIDATION_FAILED": {
      const first = Object.values(fieldErrors(error)).flat()[0];
      return first ?? error.message;
    }
    default:
      return error.message || "잠시 뒤 다시 시도해 주세요.";
  }
}
