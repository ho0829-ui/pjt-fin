/**
 * S28·S29가 함께 쓰는 제출물 규칙과 문구. 길이·크기 상한은 backend/apps/conference/models.py와 같다.
 */
import type { SubmissionDetail } from "@/api/conference";
import { fieldErrors, type ApiError } from "@/api/errors";
import { isSimulatorTypeKey, SIMULATORS } from "@/simulators";
import { stateByteLength } from "@/simulators/simulatorState";

export const SUBMISSION_TITLE_MAX_LENGTH = 100;
export const SUBMISSION_ABSTRACT_MAX_LENGTH = 2_000;
export const CONFIG_MAX_BYTES = 4_096;

export const REVIEW_NOTICE = "검수가 끝나면 학회장에 공개돼요.";

/** 서버(파이썬)와 같이 글자 단위로 센다. 이모지 하나도 한 글자다. */
export function countChars(text: string): number {
  return Array.from(text).length;
}

export function canEdit(status: SubmissionDetail["status"]): boolean {
  return status === "reviewing" || status === "rejected";
}

type ConfigRecord = Record<string, unknown>;

function asRecord(value: unknown): ConfigRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as ConfigRecord)
    : {};
}

/** 빠진 항목을 그 종류의 기본값으로 채운다. 시뮬레이터가 여는 설정과 같다. */
export function fullConfig(typeKey: string, config: unknown): ConfigRecord {
  const raw = asRecord(config);
  if (!isSimulatorTypeKey(typeKey)) return raw;
  return { ...asRecord(SIMULATORS[typeKey].DEFAULT_CONFIG), ...raw };
}

/** 항목 순서와 상관없이 같은 설정인지 비교하려고 이름순으로 늘어놓은 글자로 바꾼다. */
export function configKey(config: unknown): string {
  return JSON.stringify(config, (_key, value: unknown) =>
    typeof value === "object" && value !== null && !Array.isArray(value)
      ? Object.fromEntries(Object.entries(value).sort(([a], [b]) => (a < b ? -1 : 1)))
      : value,
  );
}

export function isConfigTooLarge(config: unknown): boolean {
  return stateByteLength(config) > CONFIG_MAX_BYTES;
}

export const CONFIG_TOO_LARGE_MESSAGE = `설정이 ${CONFIG_MAX_BYTES.toLocaleString()}바이트를 넘어요. 키나 프로세스 이름을 줄여 주세요.`;

/** 시뮬레이터 화면의 칸 이름과 같다. */
const FIELD_LABELS: Record<string, string> = {
  algorithm: "스케줄링 알고리즘",
  quantum: "타임 퀀텀",
  context_switch: "문맥 교환",
  processes: "프로세스",
  arrival: "도착",
  burst: "실행",
  id: "이름",
  url: "주소",
  dns_cached: "DNS 캐시",
  https: "HTTPS",
  tls_version: "TLS 버전",
  rtt_ms: "왕복 지연 RTT",
  packet_loss: "패킷 손실률",
  keep_alive: "연결 재사용",
  seed: "손실 시드",
  rows: "행 수",
  index: "인덱스",
  query: "조회 방식",
  selectivity: "선택도",
  fanout: "노드당 키 수",
  rows_per_page: "페이지당 행 수",
  capacity: "사물함 수",
  hash: "해시 함수",
  collision: "충돌 처리",
  max_load_factor: "최대 적재율",
  keys: "키",
};

function fieldName(path: string): string {
  const match = /^(\w+)(?:\[(\d+)\])?(?:\.(\w+))?$/.exec(path);
  if (!match) return "설정";
  const [, root = "", index, child] = match;
  const parts = [FIELD_LABELS[root] ?? "설정"];
  if (index !== undefined) parts.push(`${Number(index) + 1}번`);
  if (child !== undefined) parts.push(FIELD_LABELS[child] ?? "값");
  return parts.join(" ");
}

function reason(message: string): string {
  const max = /greater than the maximum of (\S+)/.exec(message);
  if (max) return `${max[1]} 이하로 맞춰 주세요.`;
  const min = /less than the minimum of (\S+)/.exec(message);
  if (min) return `${min[1]} 이상으로 맞춰 주세요.`;
  if (message.includes("is too long")) return "개수를 줄여 주세요.";
  if (message.includes("is too short") || message.includes("non-empty")) {
    return "비워 둘 수 없어요.";
  }
  if (message.includes("is not one of")) return "고를 수 없는 값이에요.";
  if (message.includes("is not of type")) return "값의 형식이 맞지 않아요.";
  if (message.includes("Additional properties")) return "이 실험에 없는 항목이 들어 있어요.";
  return "값을 확인해 주세요.";
}

/** 서버의 설정 검증 문구(`processes[0].burst: 31 is greater than …`)를 화면의 칸 이름으로 바꾼다. */
export function describeConfigError(message: string): string {
  const match = /^([\w.[\]]+|\(root\)): (.+)$/s.exec(message);
  if (!match) return message;
  return `${fieldName(match[1]!)}: ${reason(match[2]!)}`;
}

/** 제출·수정·삭제·좋아요 실패를 한 줄 안내로 바꾼다. */
export function describeSubmissionError(error: ApiError): string {
  switch (error.code) {
    case "RATE_LIMITED":
      return error.retryAfter != null
        ? `짧은 시간에 너무 많이 올렸어요. ${error.retryAfter}초 뒤 다시 시도해 주세요.`
        : "짧은 시간에 너무 많이 올렸어요. 잠시 뒤 다시 시도해 주세요.";
    case "AUTH_REQUIRED":
    case "AUTH_TOKEN_EXPIRED":
      return "로그인이 풀렸어요. 다시 로그인해 주세요.";
    case "NOT_FOUND":
      return "제출물이 삭제됐거나 찾을 수 없어요.";
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 네트워크를 확인한 뒤 다시 시도해 주세요.";
    case "VALIDATION_FAILED":
      return Object.values(fieldErrors(error)).flat()[0] ?? error.message;
    default:
      return error.message || "잠시 뒤 다시 시도해 주세요.";
  }
}
