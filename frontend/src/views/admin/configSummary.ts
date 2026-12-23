import { COLLISION_LABELS, HASH_LABELS } from "@/simulators/hash_table/ui/hashTableLabels";
import { INDEX_OPTIONS, QUERY_OPTIONS } from "@/simulators/db_index/ui/dbIndexLabels";
import { truncateText } from "@/views/S22-lounge/loungeFormat";

export interface ConfigRow {
  label: string;
  value: string;
}

const VALUE_MAX_LENGTH = 160;

type Config = Record<string, unknown>;

function optionLabel(
  options: ReadonlyArray<{ value: string; label: string }>,
  value: unknown,
): string {
  return options.find((option) => option.value === value)?.label ?? String(value);
}

function mapLabel(labels: Record<string, string>, value: unknown): string {
  const key = String(value);
  return Object.hasOwn(labels, key) ? labels[key]! : key;
}

function percent(value: unknown): string {
  if (typeof value !== "number") return String(value);
  const rounded = Math.round(value * 1000) / 10;
  // 소수 한 자리로는 0이 되는 작은 값은 앞의 두 숫자까지 보인다.
  if (rounded === 0 && value > 0) {
    return `${(value * 100).toLocaleString("ko-KR", { maximumSignificantDigits: 2 })}%`;
  }
  return `${rounded}%`;
}

function processList(value: unknown): string {
  if (!Array.isArray(value)) return "";
  const items = value.map((raw) => {
    const p = (raw ?? {}) as Config;
    return `${String(p.id)}(도착 ${String(p.arrival)}, 실행 ${String(p.burst)})`;
  });
  return `${items.length}개 · ${items.join(" ")}`;
}

function keyList(value: unknown): string {
  if (!Array.isArray(value)) return "";
  return value.length === 0 ? "없음" : `${value.length}개 · ${value.join(", ")}`;
}

/** 필드 이름, 화면 이름, 값 표시. 보낸 설정에 있는 필드만 보인다. */
type Field = [key: string, label: string, format: (value: unknown, config: Config) => string];

const text = (value: unknown): string => String(value);
const count = (value: unknown): string =>
  typeof value === "number" ? value.toLocaleString("ko-KR") : String(value);

const FIELDS: Record<string, readonly Field[]> = {
  cpu_scheduler: [
    ["algorithm", "알고리즘", text],
    ["quantum", "퀀텀", (v, c) => (c.algorithm === "RR" ? text(v) : "")],
    ["context_switch", "문맥 교환", text],
    ["processes", "프로세스", processList],
  ],
  url_journey: [
    ["url", "주소", text],
    ["https", "HTTPS", (v, c) => (v ? `사용 (TLS ${String(c.tls_version ?? "1.3")})` : "안 씀")],
    ["dns_cached", "DNS 캐시", (v) => (v ? "있음" : "없음")],
    ["rtt_ms", "왕복 시간", (v) => `${String(v)}ms`],
    ["packet_loss", "패킷 손실", percent],
    ["keep_alive", "연결 재사용", (v) => (v ? "함" : "안 함")],
  ],
  db_index: [
    ["rows", "행 수", count],
    ["index", "인덱스", (v) => optionLabel(INDEX_OPTIONS, v)],
    ["query", "조회", (v) => optionLabel(QUERY_OPTIONS, v)],
    ["selectivity", "결과 비율", (v, c) => (c.query === "range" ? percent(v) : "")],
    ["fanout", "노드당 자식 수", count],
    ["rows_per_page", "페이지당 행 수", count],
  ],
  hash_table: [
    ["capacity", "버킷 수", count],
    ["hash", "해시 함수", (v) => mapLabel(HASH_LABELS, v)],
    ["collision", "충돌 해결", (v) => mapLabel(COLLISION_LABELS, v)],
    ["max_load_factor", "최대 적재율", text],
    ["keys", "키", keyList],
  ],
};

/** 제출된 설정을 이름과 값으로 풀어 쓴다. 모양이 달라도 예외 없이 있는 것만 보인다. */
export function summarizeConfig(typeKey: string, raw: unknown): ConfigRow[] {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return [];
  const config = raw as Config;
  const fields = Object.hasOwn(FIELDS, typeKey) ? FIELDS[typeKey]! : [];
  return fields.flatMap(([key, label, format]) => {
    if (config[key] === undefined || config[key] === null) return [];
    const value = format(config[key], config);
    return value ? [{ label, value: truncateText(value, VALUE_MAX_LENGTH) }] : [];
  });
}
