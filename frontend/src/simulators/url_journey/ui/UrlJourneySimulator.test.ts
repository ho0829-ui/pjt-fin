import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { SIMULATORS, SIMULATOR_STATE_MAX_BYTES } from "@/simulators";
import SimulatorHost from "@/simulators/SimulatorHost.vue";
import { stateByteLength } from "@/simulators/simulatorState";
import { resolveStartState } from "@/views/S13-experiment/configPriority";

import UrlJourneySimulator from "./UrlJourneySimulator.vue";
import { buildTimeTicks, fieldErrors, nextBoundary } from "./urlJourneyHelpers";

const sel = (id: string) => `[data-testid='${id}']`;

describe("UrlJourneySimulator", () => {
  it("기본 설정: 요청 1 DNS·TCP·TLS·HTTP, 요청 2 TCP·TLS·HTTP 막대와 총 350ms를 그린다", () => {
    const wrapper = mount(UrlJourneySimulator);

    for (const id of ["1-dns", "1-tcp", "1-tls", "1-http", "2-tcp", "2-tls", "2-http"]) {
      expect(wrapper.find(sel(`url-seg-${id}`)).exists()).toBe(true);
    }
    expect(wrapper.find(sel("url-seg-2-dns")).exists()).toBe(false);
    expect(wrapper.find(sel("url-total")).text()).toBe("350ms");
    expect(wrapper.find(sel("url-retransmissions")).text()).toBe("0회");
    expect(wrapper.find(sel("url-lane-1")).text()).toContain("200ms");
    expect(wrapper.find(sel("url-lane-2")).text()).toContain("150ms");
    // 단계 이름은 색과 별개로 글자로 보인다
    expect(wrapper.find(sel("url-seg-1-tls")).text()).toContain("TLS");
    expect(wrapper.find(sel("url-row-dns")).text()).toContain("생략"); // 요청 2의 DNS
    expect(wrapper.find(sel("url-station-status-dns")).text()).toContain("진행 중");
  });

  it("Keep-Alive를 켜면 두 번째 요청이 HTTP만 남고 총 시간이 250ms로 준다", async () => {
    const wrapper = mount(UrlJourneySimulator);

    await wrapper.find(sel("url-keep-alive")).setValue(true);

    expect(wrapper.find(sel("url-total")).text()).toBe("250ms");
    expect(wrapper.find(sel("url-seg-2-tcp")).exists()).toBe(false);
    expect(wrapper.find(sel("url-seg-2-tls")).exists()).toBe(false);
    expect(wrapper.find(sel("url-seg-2-http")).exists()).toBe(true);
    expect(wrapper.find(sel("url-second-request")).text()).toContain("Keep-Alive로 연결을 재사용");
  });

  it("TLS 1.2를 고르면 450ms, HTTPS를 끄면 TLS가 생략되고 버전 버튼이 잠긴다", async () => {
    const wrapper = mount(UrlJourneySimulator);

    await wrapper.find(sel("url-tls-1.2")).trigger("click");
    expect(wrapper.find(sel("url-tls-1.2")).attributes("aria-pressed")).toBe("true");
    expect(wrapper.find(sel("url-total")).text()).toBe("450ms");

    await wrapper.find(sel("url-https")).setValue(false);
    expect(wrapper.find(sel("url-total")).text()).toBe("250ms");
    expect(wrapper.find(sel("url-tls-1.3")).attributes("disabled")).toBeDefined();
    expect(wrapper.find(sel("url-station-status-tls")).text()).toBe("생략");
  });

  it("RTT를 바꾸면 총 시간이 엔진 계산대로 바뀐다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    await wrapper.find(sel("url-rtt")).setValue("120");
    expect(wrapper.find(sel("url-total")).text()).toBe(
      `${SIMULATORS.url_journey.run({ rtt_ms: 120 }).total_ms}ms`,
    );
    expect(wrapper.find(sel("url-total")).text()).toBe("840ms");
  });

  it("패킷 손실이 있으면 재전송 횟수·막대 표시(↻)·손실 표시(✕)가 엔진 결과와 같다", () => {
    const config = { packet_loss: 0.3, seed: 1 };
    const expected = SIMULATORS.url_journey.run(config);
    expect(expected.retransmissions).toBeGreaterThan(0);

    const wrapper = mount(UrlJourneySimulator, { props: { initialConfig: config } });

    expect(wrapper.find(sel("url-retransmissions")).text()).toBe(`${expected.retransmissions}회`);
    expect(wrapper.find(sel("url-total")).text()).toBe(
      `${expected.total_ms.toLocaleString("ko-KR")}ms`,
    );
    const retried = expected.timeline.find((s) => s.retransmissions > 0)!;
    expect(wrapper.find(sel(`url-seg-${retried.request}-${retried.stage}`)).text()).toContain(
      `↻${retried.retransmissions}`,
    );
    expect(wrapper.findAll(".lost-mark")).toHaveLength(
      expected.packets.filter((p) => p.lost).length,
    );
  });

  it("다음 단계·시간 이동으로 현재 단계를 강조하고 getSimulatorState는 엔진 toSimulatorState와 같다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    const result = SIMULATORS.url_journey.run({});

    await wrapper.find(sel("url-step-btn")).trigger("click");
    expect(wrapper.find(sel("url-time")).text()).toBe("t = 50ms");
    expect(wrapper.find(sel("url-station-status-dns")).text()).toContain("완료");
    expect(wrapper.find(sel("url-station-status-tcp")).text()).toContain("진행 중");
    expect(wrapper.find(sel("url-seg-1-tcp")).classes()).toContain("seg-active");

    await wrapper.find(sel("url-time-slider")).setValue("125");
    expect(wrapper.find(sel("url-station-status-tls")).text()).toContain("진행 중");
    expect(wrapper.find(sel("url-live-region")).text()).toContain("요청 1 TLS 핸드셰이크 진행 중");
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };
    expect(vm.getSimulatorState()).toEqual(SIMULATORS.url_journey.toSimulatorState(result, 125));

    // 막대를 누르면 그 단계 시작으로 이동
    await wrapper.find(sel("url-seg-2-http")).trigger("click");
    expect(wrapper.find(sel("url-time")).text()).toBe("t = 300ms");
    expect(wrapper.find(sel("url-current-request")).text()).toContain("요청 2");

    await wrapper.find(sel("url-finish-btn")).trigger("click");
    expect(wrapper.find(sel("url-time")).text()).toBe("t = 350ms");
    expect(vm.getSimulatorState()).toMatchObject({ type: "url_journey", stage: "done", t: 350 });
    expect(wrapper.emitted("activity")?.at(-1)).toEqual([{ tick: 350, isFinished: true }]);
  });

  it("최악 설정(손실 0.5·RTT 500·URL 200자)에서도 getSimulatorState는 4KB 이하다", async () => {
    const config = {
      url: `https://campus.example/${"a".repeat(177)}`,
      packet_loss: 0.5,
      rtt_ms: 500,
      tls_version: "1.2" as const,
      seed: 7,
    };
    expect(config.url).toHaveLength(200);
    const result = SIMULATORS.url_journey.run(config);
    const wrapper = mount(UrlJourneySimulator, { props: { initialConfig: config } });
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };

    for (const span of result.timeline) {
      await wrapper.find(sel("url-time-slider")).setValue(String(span.end_ms - 1));
      const state = vm.getSimulatorState();
      expect(state).not.toBeNull();
      expect(stateByteLength(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });

  it("잘못된 입력이면 필드 아래에 오류를 보이고 실행·상태를 막는다", async () => {
    const wrapper = mount(UrlJourneySimulator);

    await wrapper.find(sel("url-rtt")).setValue("5");
    expect(wrapper.find(sel("url-error-rtt_ms")).text()).toContain("rtt_ms는 10~500 정수");
    expect(wrapper.find(sel("url-rtt")).attributes("aria-invalid")).toBe("true");
    expect(wrapper.find(sel("url-play-btn")).attributes("disabled")).toBeDefined();
    expect(wrapper.find(sel("url-step-btn")).attributes("disabled")).toBeDefined();
    expect(wrapper.find(sel("url-timeline")).exists()).toBe(false);
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };
    expect(vm.getSimulatorState()).toBeNull();
    expect(wrapper.emitted("metricsChange")?.at(-1)).toEqual([null]);

    await wrapper.find(sel("url-rtt")).setValue("");
    expect(wrapper.find(sel("url-error-rtt_ms")).exists()).toBe(true);

    await wrapper.find(sel("url-rtt")).setValue("50");
    await wrapper.find(sel("url-loss")).setValue("0.6");
    expect(wrapper.find(sel("url-error-rtt_ms")).exists()).toBe(false);
    expect(wrapper.find(sel("url-error-packet_loss")).text()).toContain("packet_loss는 0~0.5");

    await wrapper.find(sel("url-loss")).setValue("0");
    await wrapper.find(sel("url-input")).setValue("x".repeat(201));
    expect(wrapper.find(sel("url-error-url")).text()).toContain("200자 이하");

    await wrapper.find(sel("url-input")).setValue("https://campus.example/ok");
    expect(wrapper.find(sel("url-config-error")).exists()).toBe(false);
    expect(wrapper.find(sel("url-total")).text()).toBe("350ms");
  });

  it("한 가지만 바꿔 보기: Keep-Alive 켜면 250ms로 100ms 짧다", async () => {
    const wrapper = mount(UrlJourneySimulator, { props: { predictionSummary: "Keep-Alive 켜기" } });

    await wrapper.find(sel("url-compare-btn-keep_alive")).trigger("click");
    const text = wrapper.find(sel("url-compare-result")).text();
    expect(text).toContain("350ms");
    expect(text).toContain("250ms");
    expect(text).toContain("100ms 짧아요");

    await wrapper.find(sel("url-compare-btn-dns_cached")).trigger("click");
    expect(wrapper.find(sel("url-compare-result")).text()).toContain("300ms");
    expect(wrapper.text()).toContain("Keep-Alive 켜기"); // 내 예측 카드
  });
});

describe("SimulatorHost — url_journey", () => {
  it("과제(오개념) 설정이 시뮬레이터 초기값이 되고 getSimulatorState가 연결된다", () => {
    // content/network/url-journey.md 오개념 tls-version-no-latency-diff
    const start = resolveStartState({
      typeKey: "url_journey",
      assignmentConfig: { tls_version: "1.2", keep_alive: false },
      lastState: null,
      defaultConfig: { rtt_ms: 50 },
      useLastState: false,
    });
    expect(start.source).toBe("assignment");

    const wrapper = mount(SimulatorHost, {
      props: { typeKey: "url_journey", config: start.config, initialTick: start.initialTick },
    });

    expect(wrapper.find(sel("unsupported-simulator")).exists()).toBe(false);
    expect(wrapper.find(sel("url-tls-1.2")).attributes("aria-pressed")).toBe("true");
    expect(wrapper.find(sel("url-total")).text()).toBe("450ms");
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };
    expect(vm.getSimulatorState()).toMatchObject({
      type: "url_journey",
      t: 0,
      stage: "dns",
      config: { tls_version: "1.2", keep_alive: false },
    });
  });

  it("저장된 t(ms)로 다시 들어오면 그 시점부터 보인다", () => {
    const wrapper = mount(SimulatorHost, {
      props: { typeKey: "url_journey", config: { keep_alive: true }, initialTick: 210 },
    });
    expect(wrapper.find(sel("url-time")).text()).toBe("t = 210ms");
    expect(wrapper.find(sel("url-current-request")).text()).toContain("요청 2");
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };
    expect(vm.getSimulatorState()).toMatchObject({ t: 210, stage: "http", request: 2 });
  });
});

describe("urlJourneyHelpers", () => {
  it("fieldErrors는 엔진 검증으로 틀린 필드만 짚는다", () => {
    const base = SIMULATORS.url_journey.withDefaults({});
    expect(fieldErrors(base)).toEqual({});
    const errs = fieldErrors({ ...base, rtt_ms: 501, seed: 1.5 });
    expect(Object.keys(errs).sort()).toEqual(["rtt_ms", "seed"]);
  });

  it("nextBoundary는 다음 단계 경계, 끝이면 총 시간", () => {
    const result = SIMULATORS.url_journey.run({});
    expect(nextBoundary(result, 0)).toBe(50);
    expect(nextBoundary(result, 50)).toBe(100);
    expect(nextBoundary(result, 349)).toBe(350);
    expect(nextBoundary(result, 350)).toBe(350);
  });

  it("buildTimeTicks는 0과 총 시간을 포함하고 6칸 이하", () => {
    expect(buildTimeTicks(350)).toEqual([0, 100, 200, 300, 350]);
    expect(buildTimeTicks(0)).toEqual([0]);
    const ticks = buildTimeTicks(73500);
    expect(ticks[0]).toBe(0);
    expect(ticks.at(-1)).toBe(73500);
    expect(ticks.length).toBeLessThanOrEqual(8);
  });
});
