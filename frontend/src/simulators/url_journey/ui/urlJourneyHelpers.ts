import {
  DEFAULT_CONFIG,
  stagesFor,
  validateConfig,
  type RequestNo,
  type Stage,
  type StageSpan,
  type UrlJourneyConfig,
  type UrlJourneyResult,
} from "@/simulators/url_journey";

export const STAGE_ORDER: readonly Stage[] = ["dns", "tcp", "tls", "http"];

/** 단계 이름 (색과 함께 항상 글자로 표시) */
export const STAGE_LABELS: Record<Stage, string> = {
  dns: "DNS 조회",
  tcp: "TCP 3-way",
  tls: "TLS 핸드셰이크",
  http: "HTTP 요청/응답",
};

export const STAGE_SHORT: Record<Stage, string> = {
  dns: "DNS",
  tcp: "TCP",
  tls: "TLS",
  http: "HTTP",
};

/** 07-design-guide §3 물리적 비유: DNS 안내소 → TCP 다리 → TLS 금고 → 서버 건물 */
export const STAGE_STATIONS: Record<Stage, string> = {
  dns: "DNS 안내소",
  tcp: "TCP 다리",
  tls: "TLS 금고",
  http: "서버 건물",
};

const STAGE_COLOR_VARS: Record<Stage, string> = {
  dns: "var(--color-building-control-room)",
  tcp: "var(--color-building-network)",
  tls: "var(--color-building-hall)",
  http: "var(--color-building-db)",
};

export function stageColorVar(stage: Stage): string {
  return STAGE_COLOR_VARS[stage];
}

export const REQUEST_LABELS: Record<RequestNo, string> = {
  1: "요청 1 · HTML",
  2: "요청 2 · 리소스",
};

export const TOTAL_TIME_LABEL = "총 시간";

export const ENDPOINT_LABELS = {
  client: "브라우저",
  dns: "DNS 서버",
  server: "웹 서버",
} as const;

export type UrlJourneyField = keyof UrlJourneyConfig;

const FIELDS: readonly UrlJourneyField[] = [
  "url",
  "dns_cached",
  "https",
  "tls_version",
  "rtt_ms",
  "packet_loss",
  "keep_alive",
  "seed",
];

/**
 * 필드별 오류 문구. 범위 판단은 엔진 `validateConfig`에 맡긴다
 * (기본값에 그 필드 하나만 바꿔 검사 → 어느 필드가 틀렸는지 알 수 있다).
 */
export function fieldErrors(config: UrlJourneyConfig): Partial<Record<UrlJourneyField, string>> {
  const errors: Partial<Record<UrlJourneyField, string>> = {};
  for (const field of FIELDS) {
    try {
      validateConfig({ ...DEFAULT_CONFIG, [field]: config[field] });
    } catch (err: unknown) {
      errors[field] = err instanceof Error ? err.message : "값을 확인해 주세요.";
    }
  }
  return errors;
}

/** t 시점에 진행 중인 단계 (엔진 toSimulatorState와 같은 규칙: start ≤ t < end) */
export function spanAt(result: UrlJourneyResult, t: number): StageSpan | null {
  return result.timeline.find((s) => s.start_ms <= t && t < s.end_ms) ?? null;
}

export type SpanStatus = "done" | "active" | "pending";

export function spanStatus(span: StageSpan, t: number): SpanStatus {
  if (span.end_ms <= t) return "done";
  if (span.start_ms <= t) return "active";
  return "pending";
}

/** "다음 단계로": t보다 뒤에 있는 가장 가까운 단계 경계 */
export function nextBoundary(result: UrlJourneyResult, t: number): number {
  for (const span of result.timeline) {
    if (span.end_ms > t) return span.end_ms;
  }
  return result.total_ms;
}

export type StationStatus = SpanStatus | "skipped";

export interface StationView {
  stage: Stage;
  status: StationStatus;
  ms: number | null;
  retransmissions: number;
}

/**
 * 지금 보여 줄 요청의 4개 정거장 상태.
 * 끝났으면 요청 2를 모두 끝난 상태로 보여 준다.
 */
export function stationsAt(
  result: UrlJourneyResult,
  t: number,
): { request: RequestNo; stations: StationView[] } {
  const current = spanAt(result, t);
  const request: RequestNo = current?.request ?? (t >= result.total_ms ? 2 : 1);
  const used = new Set(stagesFor(result.config, request));
  const stations = STAGE_ORDER.map<StationView>((stage) => {
    const span = result.timeline.find((s) => s.request === request && s.stage === stage);
    if (!used.has(stage) || !span) {
      return { stage, status: "skipped", ms: null, retransmissions: 0 };
    }
    return {
      stage,
      status: spanStatus(span, t),
      ms: span.end_ms - span.start_ms,
      retransmissions: span.retransmissions,
    };
  });
  return { request, stations };
}

export interface StageRow {
  stage: Stage;
  /** 요청별 소요 시간 (생략하면 null) */
  request1: number | null;
  request2: number | null;
  total: number;
  retransmissions: number;
}

export function stageRows(result: UrlJourneyResult): StageRow[] {
  return STAGE_ORDER.map((stage) => {
    const of = (request: RequestNo) => {
      const span = result.timeline.find((s) => s.request === request && s.stage === stage);
      return span ? span.end_ms - span.start_ms : null;
    };
    return {
      stage,
      request1: of(1),
      request2: of(2),
      total: result.stage_ms[stage],
      retransmissions: result.timeline
        .filter((s) => s.stage === stage)
        .reduce((sum, s) => sum + s.retransmissions, 0),
    };
  });
}

/** 요청이 거친 단계 이름 (예: "DNS → TCP → TLS → HTTP") */
export function requestPath(result: UrlJourneyResult, request: RequestNo): string {
  return result.timeline
    .filter((s) => s.request === request)
    .map((s) => STAGE_SHORT[s.stage])
    .join(" → ");
}

/** 두 번째 요청이 짧아지는(또는 아닌) 이유 한 줄 */
export function secondRequestReason(config: UrlJourneyConfig): string {
  const handshake = config.https ? "TCP·TLS" : "TCP";
  const connection = config.keep_alive
    ? `Keep-Alive로 연결을 재사용해서 ${handshake} 연결 과정 없이 HTTP만 주고받아요.`
    : `Keep-Alive가 꺼져 있어 ${handshake} 연결을 처음부터 다시 맺어요.`;
  const dns = config.dns_cached
    ? "DNS는 이미 캐시에 있어서 두 요청 모두 조회하지 않아요."
    : "DNS는 첫 요청 때 캐시됐어요.";
  return `${connection} ${dns}`;
}

/** 장면에 보여 줄 주소. 입력한 주소는 두고 앞부분만 HTTPS 설정에 맞춘다 */
export function displayUrl(config: UrlJourneyConfig): string {
  return config.url.replace(/^https?:\/\//i, config.https ? "https://" : "http://");
}

/** TCP 단계에 메시지가 2개만 보이는 이유 (엔진 규칙 2: 마지막 ACK는 다음 메시지에 실음) */
export function tcpAckNote(config: UrlJourneyConfig): string {
  const next = config.https ? "ClientHello" : "GET";
  return `TCP 3-way의 마지막 ACK는 브라우저가 답을 기다리지 않고 보내서 시간이 더 들지 않아요. 여기서는 바로 다음 메시지(${next})에 함께 실어 보내요.`;
}

export interface CompareVariant {
  key: "keep_alive" | "dns_cached" | "tls_version" | "https";
  label: string;
  patch: Partial<UrlJourneyConfig>;
}

/** 지금 설정에서 한 가지만 바꿔 보는 비교 후보 (예측 퀴즈 q1·q2와 같은 축) */
export function compareVariants(config: UrlJourneyConfig): CompareVariant[] {
  const variants: CompareVariant[] = [
    {
      key: "keep_alive",
      label: config.keep_alive ? "Keep-Alive 끄면" : "Keep-Alive 켜면",
      patch: { keep_alive: !config.keep_alive },
    },
    {
      key: "dns_cached",
      label: config.dns_cached ? "DNS 캐시 끄면" : "DNS 캐시 켜면",
      patch: { dns_cached: !config.dns_cached },
    },
  ];
  if (config.https) {
    const other = config.tls_version === "1.3" ? "1.2" : "1.3";
    variants.push({ key: "tls_version", label: `TLS ${other}이면`, patch: { tls_version: other } });
  }
  variants.push({
    key: "https",
    label: config.https ? "HTTPS 끄면" : "HTTPS 켜면",
    patch: { https: !config.https },
  });
  return variants;
}

/** 시간축 눈금 (ms). 6칸 이하가 되는 깔끔한 간격 */
export function buildTimeTicks(totalMs: number): number[] {
  if (totalMs <= 0) return [0];
  const steps = [10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 25000];
  const step = steps.find((s) => totalMs / s <= 6) ?? Math.ceil(totalMs / 6);
  const ticks: number[] = [];
  for (let v = 0; v < totalMs; v += step) ticks.push(v);
  // 마지막 눈금과 총 시간이 너무 붙으면 겹치지 않게 뺀다
  if (ticks.length > 1 && totalMs - ticks[ticks.length - 1]! < step / 2) ticks.pop();
  ticks.push(totalMs);
  return ticks;
}

export function percentOf(ms: number, totalMs: number): number {
  if (totalMs <= 0) return 0;
  return Math.max(0, Math.min(100, (ms / totalMs) * 100));
}

export function formatMs(ms: number): string {
  return `${ms.toLocaleString("ko-KR")}ms`;
}

/** 화면 읽기 안내: 시각을 넣지 않아 같은 단계 안에서는 문구가 바뀌지 않는다 */
export function buildStageAnnouncement(result: UrlJourneyResult, t: number): string {
  const span = spanAt(result, t);
  if (!span) return `두 요청 완료. 총 ${result.total_ms}ms`;
  const retrans = span.retransmissions > 0 ? `, 재전송 ${span.retransmissions}회` : "";
  return `요청 ${span.request} ${STAGE_LABELS[span.stage]} 진행 중${retrans}`;
}

/** 시간 슬라이더의 aria-valuetext */
export function buildSliderText(result: UrlJourneyResult, t: number): string {
  return `t=${t}ms, ${buildStageAnnouncement(result, t)}`;
}
