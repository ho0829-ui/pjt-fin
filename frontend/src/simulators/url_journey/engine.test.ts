import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { SIMULATOR_STATE_MAX_BYTES } from "../types";
import {
  DEFAULT_CONFIG,
  MAX_RETRANSMISSIONS,
  MAX_URL_LENGTH,
  mulberry32,
  RTO_FACTOR,
  run,
  type UrlJourneyConfig,
  UrlJourneyConfigError,
} from "./engine";
import { toSimulatorState } from "./state";

const bytes = (v: unknown) => new TextEncoder().encode(JSON.stringify(v)).length;
const spans = (r: ReturnType<typeof run>) =>
  r.timeline.map((s) => `${s.request}:${s.stage} ${s.start_ms}-${s.end_ms}`);
/** 정해진 값을 차례로 돌려주고, 다 쓰면 fallback */
const sequence = (values: number[], fallback = 0.99) => {
  let i = 0;
  return () => (i < values.length ? values[i++]! : fallback);
};

describe("손 계산 기대값 (RTT 50ms, 손실 0)", () => {
  it("기본값: 첫 요청 DNS·TCP·TLS·HTTP 200ms + 두 번째 TCP·TLS·HTTP 150ms = 350ms", () => {
    const r = run();
    expect(spans(r)).toEqual([
      "1:dns 0-50",
      "1:tcp 50-100",
      "1:tls 100-150",
      "1:http 150-200",
      "2:tcp 200-250",
      "2:tls 250-300",
      "2:http 300-350",
    ]);
    expect(r.total_ms).toBe(350);
    expect(r.requests.map((q) => q.ms)).toEqual([200, 150]);
    expect(r.stage_ms).toEqual({ dns: 50, tcp: 100, tls: 100, http: 100 });
    expect(r.retransmissions).toBe(0);
    expect(r.packets).toHaveLength(14);
  });

  it("keep_alive: 두 번째 요청은 HTTP만 → 200 + 50 = 250ms", () => {
    const r = run({ keep_alive: true });
    expect(spans(r).slice(4)).toEqual(["2:http 200-250"]);
    expect(r.total_ms).toBe(250);
  });

  it("TLS 1.2: 핸드셰이크 2 RTT → 연결마다 +50ms = 450ms", () => {
    const r = run({ tls_version: "1.2" });
    expect(r.total_ms).toBe(450);
    expect(r.timeline.filter((s) => s.stage === "tls").map((s) => s.rtts)).toEqual([2, 2]);
    expect(
      r.packets.filter((p) => p.stage === "tls" && p.request === 1).map((p) => p.label),
    ).toEqual([
      "ClientHello",
      "ServerHello, Certificate, ServerHelloDone",
      "ClientKeyExchange, ChangeCipherSpec, Finished",
      "ChangeCipherSpec, Finished",
    ]);
  });

  it("https 끔: TLS 생략 → 150 + 100 = 250ms", () => {
    const r = run({ https: false });
    expect(r.timeline.some((s) => s.stage === "tls")).toBe(false);
    expect(r.total_ms).toBe(250);
  });

  it("dns_cached: DNS 생략 → 150 + 150 = 300ms", () => {
    const r = run({ dns_cached: true });
    expect(r.timeline[0]!.stage).toBe("tcp");
    expect(r.total_ms).toBe(300);
    expect(r.stage_ms.dns).toBe(0);
  });

  it("규칙 4: 홀수 RTT 51ms → 가는 길 25, 오는 길 26", () => {
    const r = run({ rtt_ms: 51 });
    const syn = r.packets.find((p) => p.label === "SYN")!;
    const synAck = r.packets.find((p) => p.label === "SYN-ACK")!;
    expect([syn.sent_ms, syn.arrive_ms, synAck.sent_ms, synAck.arrive_ms]).toEqual([
      51, 76, 76, 102,
    ]);
    expect(r.total_ms).toBe(7 * 51);
  });

  it("메시지는 클라이언트↔DNS / 클라이언트↔서버", () => {
    const r = run();
    expect(r.packets.slice(0, 2)).toMatchObject([
      { label: "DNS Query", from: "client", to: "dns", sent_ms: 0, arrive_ms: 25 },
      { label: "DNS Response", from: "dns", to: "client", sent_ms: 25, arrive_ms: 50 },
    ]);
    expect(r.packets.at(-1)).toMatchObject({ label: "200 OK", from: "server", to: "client" });
  });
});

describe("패킷 손실 (규칙 5)", () => {
  it("DNS Query 손실 → RTO 100 뒤 재전송, 이번엔 Response 손실 → 또 100 뒤 → 성공: DNS 250ms, 총 550ms", () => {
    const r = run({ packet_loss: 0.3 }, sequence([0.1, 0.9, 0.2]));
    expect(r.timeline[0]).toMatchObject({
      stage: "dns",
      start_ms: 0,
      end_ms: 250,
      retransmissions: 2,
    });
    expect(
      r.packets
        .filter((p) => p.stage === "dns")
        .map((p) => [p.label, p.sent_ms, p.arrive_ms, p.lost, p.retransmit]),
    ).toEqual([
      ["DNS Query", 0, null, true, false],
      ["DNS Query", 100, 125, false, true],
      ["DNS Response", 125, null, true, true],
      ["DNS Query", 200, 225, false, true],
      ["DNS Response", 225, 250, false, true],
    ]);
    expect(r.total_ms).toBe(350 + 2 * RTO_FACTOR * 50);
    expect(r.retransmissions).toBe(2);
  });

  it("요청이 손실되면 답장 난수를 뽑지 않는다", () => {
    let draws = 0;
    run({ packet_loss: 0.5 }, () => (draws++ === 0 ? 0 : 0.99));
    // 첫 요청 손실(1) + 재전송 성공(요청·답장 2) + 나머지 6왕복 × 2
    expect(draws).toBe(1 + 2 + 6 * 2);
  });

  it("상한: 늘 손실이어도 왕복마다 재전송 10번 뒤 성공", () => {
    const r = run({ packet_loss: 0.5 }, () => 0);
    expect(MAX_RETRANSMISSIONS).toBe(10);
    expect(r.timeline.every((s) => s.retransmissions === 10)).toBe(true);
    expect(r.total_ms).toBe(7 * (10 * 100 + 50));
    expect(r.retransmissions).toBe(70);
  });

  it("상한에 닿은 마지막 시도는 난수를 뽑지 않는다 (뒤 단계의 손실이 밀리지 않게)", () => {
    let draws = 0;
    run({ packet_loss: 0.5 }, () => (draws++ < MAX_RETRANSMISSIONS ? 0 : 0.99));
    // DNS: 손실 10번(10) + 강제 성공(0) / 나머지 6왕복 × 2
    expect(draws).toBe(MAX_RETRANSMISSIONS + 6 * 2);
  });

  it("seed가 같으면 같은 결과, 손실 0이면 재전송 0", () => {
    const cfg = { packet_loss: 0.3, seed: 7 };
    expect(run(cfg)).toEqual(run(cfg));
    expect(run({ seed: 7 }).retransmissions).toBe(0);
    const totals = new Set(
      Array.from({ length: 20 }, (_, s) => run({ packet_loss: 0.3, seed: s }).total_ms),
    );
    expect(totals.size).toBeGreaterThan(1);
  });

  it("mulberry32: 0 이상 1 미만, 음수·큰 seed도 동작", () => {
    for (const seed of [0, 1, -1, 2 ** 40]) {
      const r = mulberry32(seed);
      for (let i = 0; i < 100; i++) {
        const v = r();
        expect(v).toBeGreaterThanOrEqual(0);
        expect(v).toBeLessThan(1);
      }
    }
  });
});

describe("기본값·검증", () => {
  it("DEFAULT_CONFIG가 openapi 스키마 기본값과 같다", () => {
    const schemaPath = resolve(
      import.meta.dirname,
      "../../../../docs/openapi/schemas/experiment-types/url_journey.json",
    );
    const { properties } = JSON.parse(readFileSync(schemaPath, "utf-8"));
    expect(DEFAULT_CONFIG).toEqual(
      Object.fromEntries(
        Object.entries(properties).map(([k, v]) => [k, (v as { default: unknown }).default]),
      ),
    );
  });

  it.each([
    [{ url: 1 }, /url/],
    [{ url: "a".repeat(MAX_URL_LENGTH + 1) }, /url/],
    [{ dns_cached: "yes" }, /dns_cached/],
    [{ https: 1 }, /https/],
    [{ keep_alive: 0 }, /keep_alive/],
    [{ tls_version: "1.1" }, /TLS/],
    [{ rtt_ms: 9 }, /rtt_ms/],
    [{ rtt_ms: 501 }, /rtt_ms/],
    [{ rtt_ms: 50.5 }, /rtt_ms/],
    [{ packet_loss: -0.1 }, /packet_loss/],
    [{ packet_loss: 0.6 }, /packet_loss/],
    [{ packet_loss: Number.NaN }, /packet_loss/],
    [{ seed: 1.5 }, /seed/],
    [{ seed: "1" }, /seed/],
  ])("잘못된 설정은 에러 %#", (cfg, message) => {
    expect(() => run(cfg as never)).toThrow(UrlJourneyConfigError);
    expect(() => run(cfg as never)).toThrow(message);
  });

  it("url은 계산에 쓰지 않는다 (빈 문자열·200자 허용)", () => {
    expect(run({ url: "" }).total_ms).toBe(350);
    expect(run({ url: "a".repeat(MAX_URL_LENGTH) }).total_ms).toBe(350);
  });

  it("순수 함수: 같은 입력 → 같은 결과, 입력을 바꾸지 않는다", () => {
    const input = { ...DEFAULT_CONFIG, packet_loss: 0.2 };
    const frozen = structuredClone(input);
    expect(run(input)).toEqual(run(input));
    expect(input).toEqual(frozen);
  });
});

describe("불변 조건 (무작위 설정 400개)", () => {
  const rand = mulberry32(20261211);
  const configs: UrlJourneyConfig[] = Array.from({ length: 400 }, (_, i) => ({
    url: "https://campus.example/lab",
    dns_cached: rand() < 0.5,
    https: rand() < 0.5,
    tls_version: rand() < 0.5 ? "1.2" : "1.3",
    rtt_ms: 10 + Math.floor(rand() * 491),
    packet_loss: i % 5 === 0 ? 0 : Math.round(rand() * 50) / 100,
    keep_alive: rand() < 0.5,
    seed: Math.floor(rand() * 2 ** 31) - 2 ** 30,
  }));

  it("시간·재전송·패킷·4KB 규칙을 모두 지킨다", () => {
    for (const config of configs) {
      const r = run(config);
      const { rtt_ms: rtt } = config;
      // 단계는 빈틈없이 이어지고, 각 단계 = 왕복 수 × rtt + 재전송 × RTO
      let at = 0;
      for (const s of r.timeline) {
        expect(s.start_ms).toBe(at);
        expect(s.end_ms - s.start_ms).toBe(s.rtts * rtt + s.retransmissions * RTO_FACTOR * rtt);
        expect(s.retransmissions).toBeLessThanOrEqual(s.rtts * MAX_RETRANSMISSIONS);
        at = s.end_ms;
      }
      expect(r.total_ms).toBe(at);
      expect(r.requests[1]!.start_ms).toBe(r.requests[0]!.end_ms);
      // 실패한 시도마다 손실 메시지는 정확히 1개
      expect(r.packets.filter((p) => p.lost)).toHaveLength(r.retransmissions);
      if (config.packet_loss === 0) expect(r.retransmissions).toBe(0);
      // 보낸 시각 순, 도착은 보낸 뒤
      r.packets.forEach((p, i) => {
        if (i > 0) expect(p.sent_ms).toBeGreaterThanOrEqual(r.packets[i - 1]!.sent_ms);
        if (p.arrive_ms !== null) expect(p.arrive_ms).toBeGreaterThan(p.sent_ms);
      });
      for (const t of [0, Math.floor(r.total_ms / 3), r.total_ms - 1, r.total_ms]) {
        expect(bytes(toSimulatorState(r, t))).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
      }
    }
  });
});

describe("simulator_state", () => {
  it("t의 단계와 그 단계에서 t까지 보낸 메시지를 담는다", () => {
    const r = run();
    expect(toSimulatorState(r, 0)).toMatchObject({
      type: "url_journey",
      t: 0,
      stage: "dns",
      request: 1,
      packets: [{ label: "DNS Query" }],
      packets_omitted: 0,
    });
    expect(toSimulatorState(r, 25).packets.map((p) => p.label)).toEqual([
      "DNS Query",
      "DNS Response",
    ]);
    expect(toSimulatorState(r, 50)).toMatchObject({ stage: "tcp", packets: [{ label: "SYN" }] });
    expect(toSimulatorState(r, 210)).toMatchObject({ stage: "tcp", request: 2 });
    expect(toSimulatorState(r, 350)).toMatchObject({ stage: "done", request: null, packets: [] });
  });

  it.each([
    [Number.NaN, 0],
    [-5, 0],
    [49.9, 49],
    [Number.POSITIVE_INFINITY, 350],
  ])("t = %d → %d", (t, expected) => {
    const s = toSimulatorState(run(), t);
    expect(s.t).toBe(expected);
    expect(JSON.parse(JSON.stringify(s)).t).toBe(expected);
  });

  it("재전송이 가장 많고 url이 200자여도 4KB 이내 (오래된 메시지부터 생략)", () => {
    const r = run(
      { packet_loss: 0.5, tls_version: "1.2", rtt_ms: 500, url: "가".repeat(MAX_URL_LENGTH) },
      () => 0,
    );
    let omitted = 0;
    for (let t = 0; t <= r.total_ms; t += 250) {
      const s = toSimulatorState(r, t);
      expect(bytes(s)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
      omitted = Math.max(omitted, s.packets_omitted);
    }
    expect(omitted).toBeGreaterThan(0);
  });
});
