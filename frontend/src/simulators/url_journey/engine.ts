import type { UrlJourneyConfig as UrlJourneyConfigSchema } from "../config.generated";

/**
 * "URL을 치면 일어나는 일" 시뮬레이터 엔진 (F-SIM, docs/spec/11-experiment-types.md#url_journey).
 * `run(config) → 결과` 순수 함수. 화면·브라우저 API에 의존하지 않는다
 * (콘텐츠 정답 검증 스크립트가 Node에서 같은 엔진을 쓴다 — D29).
 *
 * 명세에 없는 규칙 (2026-12-11 결정, 명세 반영 요청):
 * 1. 요청은 항상 2번 (1 = HTML, 2 = 그 페이지의 리소스). 두 번째 요청은 첫 요청이 끝나자마자 시작한다
 * 2. 단계별 왕복 수: DNS 1 (dns_cached면 생략), TCP 1 (마지막 ACK는 다음 메시지에 실음),
 *    TLS 1.3 = 1 / 1.2 = 2 (https = false면 생략), HTTP 1
 * 3. 두 번째 요청: DNS는 첫 요청 때 캐시되어 항상 생략. keep_alive면 HTTP만,
 *    아니면 TCP·TLS부터 다시 (TLS 세션 재개 없음)
 * 4. 편도 시간: 보내는 쪽 floor(rtt / 2), 답장 ceil(rtt / 2) → ms가 정수, 왕복 = rtt
 * 5. 패킷 손실: 메시지마다 seed 난수(mulberry32)를 1번 뽑아 packet_loss보다 작으면 손실.
 *    요청이 손실되면 답장은 없다 (난수도 뽑지 않음). 요청·답장 중 하나라도 손실되면
 *    요청을 보낸 시각부터 RTO = 2 × rtt 뒤에 요청을 다시 보낸다 (재전송 1회).
 *    → 왕복 하나의 시간 = 재전송 수 × RTO + rtt.
 *    같은 왕복은 재전송 10번까지, 그다음 시도는 난수 없이 성공 (무한 반복 방지)
 * 6. 결과 단위는 ms (정수). 서버·DNS 처리 시간은 0
 * 7. url은 표시용 (계산에 쓰지 않음). simulator_state 4KB 상한 때문에 200자 이하
 */

/** 설정 형식 = openapi 스키마에서 생성된 타입 (손으로 만들지 않는다) */
export type UrlJourneyConfig = UrlJourneyConfigSchema;

/** 스키마 기본값 (docs/openapi/schemas/experiment-types/url_journey.json, 테스트로 일치 확인) */
export const DEFAULT_CONFIG: UrlJourneyConfig = {
  url: "https://campus.example/lab",
  dns_cached: false,
  https: true,
  tls_version: "1.3",
  rtt_ms: 50,
  packet_loss: 0,
  keep_alive: false,
  seed: 1,
};

export const MAX_URL_LENGTH = 200;
/** 규칙 5: 왕복 하나의 재전송 상한 */
export const MAX_RETRANSMISSIONS = 10;
/** 규칙 5: RTO = RTO_FACTOR × rtt */
export const RTO_FACTOR = 2;

export type Stage = "dns" | "tcp" | "tls" | "http";
export type Endpoint = "client" | "dns" | "server";
export type RequestNo = 1 | 2;

/** 메시지 하나 */
export interface Packet {
  request: RequestNo;
  stage: Stage;
  label: string;
  from: Endpoint;
  to: Endpoint;
  sent_ms: number;
  /** 손실되면 null */
  arrive_ms: number | null;
  lost: boolean;
  /** 재전송한 요청인지 */
  retransmit: boolean;
}

/** 단계 하나 (요청별) */
export interface StageSpan {
  request: RequestNo;
  stage: Stage;
  start_ms: number;
  end_ms: number;
  /** 성공한 왕복 수 (규칙 2) */
  rtts: number;
  retransmissions: number;
}

export interface RequestSpan {
  request: RequestNo;
  start_ms: number;
  end_ms: number;
  ms: number;
}

export interface UrlJourneyResult {
  /** 기본값을 채운 실제 설정 */
  config: UrlJourneyConfig;
  /** 단계별 타임라인 (시간 순, 생략한 단계는 없다) */
  timeline: StageSpan[];
  /** 단계별 소요 시간 합 (두 요청 합산, 생략하면 0) */
  stage_ms: Record<Stage, number>;
  requests: RequestSpan[];
  retransmissions: number;
  total_ms: number;
  /** 보낸 메시지 (보낸 시각 순) */
  packets: Packet[];
}

export class UrlJourneyConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "UrlJourneyConfigError";
  }
}

/** 설정 일부만 줘도 동작하게 기본값을 채운다 (공통 규칙: 모든 필드는 기본값이 있다) */
export function withDefaults(config: Partial<UrlJourneyConfig> = {}): UrlJourneyConfig {
  return {
    url: config.url ?? DEFAULT_CONFIG.url,
    dns_cached: config.dns_cached ?? DEFAULT_CONFIG.dns_cached,
    https: config.https ?? DEFAULT_CONFIG.https,
    tls_version: config.tls_version ?? DEFAULT_CONFIG.tls_version,
    rtt_ms: config.rtt_ms ?? DEFAULT_CONFIG.rtt_ms,
    packet_loss: config.packet_loss ?? DEFAULT_CONFIG.packet_loss,
    keep_alive: config.keep_alive ?? DEFAULT_CONFIG.keep_alive,
    seed: config.seed ?? DEFAULT_CONFIG.seed,
  };
}

/** 스키마 범위 검사. 콘텐츠 JSON이 그대로 들어와도 안전하게 */
export function validateConfig(config: UrlJourneyConfig): void {
  const { url, dns_cached, https, tls_version, rtt_ms, packet_loss, keep_alive, seed } = config;
  if (typeof url !== "string" || url.length > MAX_URL_LENGTH) {
    throw new UrlJourneyConfigError(`url은 ${MAX_URL_LENGTH}자 이하 문자열`);
  }
  for (const [name, value] of Object.entries({ dns_cached, https, keep_alive })) {
    if (typeof value !== "boolean") throw new UrlJourneyConfigError(`${name}는 true/false`);
  }
  if (!["1.2", "1.3"].includes(tls_version)) {
    throw new UrlJourneyConfigError(`알 수 없는 TLS 버전: ${String(tls_version)}`);
  }
  if (!Number.isInteger(rtt_ms) || rtt_ms < 10 || rtt_ms > 500) {
    throw new UrlJourneyConfigError("rtt_ms는 10~500 정수");
  }
  if (typeof packet_loss !== "number" || !(packet_loss >= 0 && packet_loss <= 0.5)) {
    throw new UrlJourneyConfigError("packet_loss는 0~0.5");
  }
  if (!Number.isSafeInteger(seed)) throw new UrlJourneyConfigError("seed는 정수");
}

/** 시드 난수 (mulberry32). 0 이상 1 미만 */
export function mulberry32(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let x = Math.imul(s ^ (s >>> 15), 1 | s);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

/** 단계별 왕복의 메시지 이름 [요청, 답장] */
function exchanges(stage: Stage, tls: UrlJourneyConfig["tls_version"]): [string, string][] {
  switch (stage) {
    case "dns":
      return [["DNS Query", "DNS Response"]];
    case "tcp":
      return [["SYN", "SYN-ACK"]];
    case "tls":
      return tls === "1.3"
        ? [["ClientHello", "ServerHello, Finished"]]
        : [
            ["ClientHello", "ServerHello, Certificate, ServerHelloDone"],
            ["ClientKeyExchange, ChangeCipherSpec, Finished", "ChangeCipherSpec, Finished"],
          ];
    case "http":
      return [["GET", "200 OK"]];
  }
}

/** 요청별로 거치는 단계 (규칙 2·3) */
export function stagesFor(config: UrlJourneyConfig, request: RequestNo): Stage[] {
  const stages: Stage[] = [];
  if (request === 1 && !config.dns_cached) stages.push("dns");
  if (request === 1 || !config.keep_alive) {
    stages.push("tcp");
    if (config.https) stages.push("tls");
  }
  stages.push("http");
  return stages;
}

/**
 * 설정을 받아 두 요청의 타임라인을 계산한다.
 * `random`은 테스트에서 손실을 정해 두려고 넘긴다 (기본 = seed의 mulberry32).
 */
export function run(
  input: Partial<UrlJourneyConfig> = {},
  random?: () => number,
): UrlJourneyResult {
  const config = withDefaults(input);
  validateConfig(config);
  const draw = random ?? mulberry32(config.seed);
  const rtt = config.rtt_ms;
  const up = Math.floor(rtt / 2);
  const rto = RTO_FACTOR * rtt;
  const lostNow = () => draw() < config.packet_loss;

  const packets: Packet[] = [];
  const timeline: StageSpan[] = [];
  const requests: RequestSpan[] = [];
  let now = 0;

  for (const request of [1, 2] as const) {
    const requestStart = now;
    for (const stage of stagesFor(config, request)) {
      const peer: Endpoint = stage === "dns" ? "dns" : "server";
      const start = now;
      let retransmissions = 0;
      const pairs = exchanges(stage, config.tls_version);
      for (const [ask, answer] of pairs) {
        for (let attempt = 0; ; attempt++) {
          const sendAt = now;
          const forced = attempt === MAX_RETRANSMISSIONS; // 규칙 5: 마지막 시도는 성공
          const askLost = !forced && lostNow();
          packets.push({
            request,
            stage,
            label: ask,
            from: "client",
            to: peer,
            sent_ms: sendAt,
            arrive_ms: askLost ? null : sendAt + up,
            lost: askLost,
            retransmit: attempt > 0,
          });
          let answerLost = false;
          if (!askLost) {
            answerLost = !forced && lostNow();
            packets.push({
              request,
              stage,
              label: answer,
              from: peer,
              to: "client",
              sent_ms: sendAt + up,
              arrive_ms: answerLost ? null : sendAt + rtt,
              lost: answerLost,
              retransmit: attempt > 0,
            });
          }
          if (!askLost && !answerLost) {
            now = sendAt + rtt;
            break;
          }
          retransmissions += 1;
          now = sendAt + rto;
        }
      }
      timeline.push({
        request,
        stage,
        start_ms: start,
        end_ms: now,
        rtts: pairs.length,
        retransmissions,
      });
    }
    requests.push({ request, start_ms: requestStart, end_ms: now, ms: now - requestStart });
  }

  const stage_ms: Record<Stage, number> = { dns: 0, tcp: 0, tls: 0, http: 0 };
  for (const span of timeline) stage_ms[span.stage] += span.end_ms - span.start_ms;

  return {
    config,
    timeline,
    stage_ms,
    requests,
    retransmissions: timeline.reduce((sum, s) => sum + s.retransmissions, 0),
    total_ms: now,
    packets,
  };
}
