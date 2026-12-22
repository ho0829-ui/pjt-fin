import { readFileSync } from "node:fs";

import { type DOMWrapper, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SIMULATORS, SIMULATOR_STATE_MAX_BYTES } from "@/simulators";
import SimulatorHost from "@/simulators/SimulatorHost.vue";
import { stateByteLength } from "@/simulators/simulatorState";
import { resolveStartState } from "@/views/S13-experiment/configPriority";

import UrlJourneySimulator from "./UrlJourneySimulator.vue";
import {
  buildTimeTicks,
  fieldErrors,
  nextBoundary,
  secondRequestReason,
} from "./urlJourneyHelpers";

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

describe("UrlJourneySimulator — 설명 문구", () => {
  it("HTTPS를 끄면 장면의 주소도 http://로 보이고, 입력한 주소는 그대로다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    expect(wrapper.find(sel("url-scene-url")).text()).toBe("https://campus.example/lab");

    await wrapper.find(sel("url-https")).setValue(false);

    expect(wrapper.find(sel("url-scene-url")).text()).toBe("http://campus.example/lab");
    expect((wrapper.find(sel("url-input")).element as HTMLInputElement).value).toBe(
      "https://campus.example/lab",
    );
  });

  it("DNS 캐시를 켜면 '첫 요청 때 캐시됐어요'라고 하지 않는다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    expect(wrapper.find(sel("url-second-request")).text()).toContain("DNS는 첫 요청 때 캐시됐어요");

    await wrapper.find(sel("url-dns-cached")).setValue(true);

    const text = wrapper.find(sel("url-second-request")).text();
    expect(text).toContain("DNS는 이미 캐시에 있어서 두 요청 모두 조회하지 않아요");
    expect(text).not.toContain("첫 요청 때 캐시");
  });

  it("HTTPS가 꺼져 있으면 두 번째 요청 설명에 TLS가 나오지 않는다", () => {
    const base = SIMULATORS.url_journey.withDefaults({ https: false });
    for (const keep_alive of [true, false]) {
      expect(secondRequestReason({ ...base, keep_alive })).not.toContain("TLS");
      expect(secondRequestReason({ ...base, keep_alive, https: true })).toContain("TCP·TLS");
    }
  });

  it("마지막 ACK가 실리는 메시지를 모든 단계에서 똑같이 설명하고, 그 이름은 엔진의 다음 메시지와 같다", async () => {
    for (const https of [true, false]) {
      const wrapper = mount(UrlJourneySimulator, { props: { initialConfig: { https } } });
      const { packets, timeline } = SIMULATORS.url_journey.run({ https });
      const next = packets[packets.findIndex((p) => p.label === "SYN-ACK") + 1]!;
      const note = () => wrapper.find(sel("url-tcp-ack-note")).text();
      const first = note();
      expect(first).toContain("마지막 ACK");
      expect(first).toContain(`(${next.label})`);

      // 단계에 따라 나타났다 사라지면 타임라인이 밀린다 → 메시지 칸 밖에 늘 둔다
      expect(wrapper.find(sel("url-packets")).find(sel("url-tcp-ack-note")).exists()).toBe(false);
      for (let i = 0; i < timeline.length; i++) {
        await wrapper.find(sel("url-step-btn")).trigger("click");
        expect(note()).toBe(first);
      }
      expect(wrapper.find(sel("url-packets")).text()).toContain("두 요청이 모두 끝났어요");
    }
  });
});

describe("UrlJourneySimulator — 숫자 입력", () => {
  /** 키 입력처럼 input만 보낸다 (setValue는 change까지 보내 입력을 마친 것이 된다) */
  async function typeInto(input: DOMWrapper<Element>, text: string): Promise<void> {
    (input.element as HTMLInputElement).value = text;
    await input.trigger("input");
  }

  it("손실률 0.05를 한 글자씩 쳐도 칸의 글자가 되돌아가지 않는다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    const input = wrapper.find(sel("url-loss"));
    const el = input.element as HTMLInputElement;

    await typeInto(input, "0");
    await typeInto(input, "0.0");
    expect(el.value).toBe("0.0");
    await typeInto(input, `${el.value}5`);

    expect(el.value).toBe("0.05");
    expect(wrapper.find(sel("url-error-packet_loss")).exists()).toBe(false);
    const vm = wrapper.vm as unknown as { getSimulatorState: () => unknown };
    expect(vm.getSimulatorState()).toMatchObject({ config: { packet_loss: 0.05 } });
  });

  it("입력을 마치면 숫자로 정리하고, 슬라이더로 바꾸면 칸도 따라온다", async () => {
    const wrapper = mount(UrlJourneySimulator);
    const input = wrapper.find(sel("url-loss"));
    const el = input.element as HTMLInputElement;

    await typeInto(input, "0.10");
    expect(el.value).toBe("0.10");
    await input.trigger("change");
    expect(el.value).toBe("0.1");

    await typeInto(input, "0.20");
    await wrapper.find("[aria-label='패킷 손실률 슬라이더']").setValue("0.3");
    expect(el.value).toBe("0.3");
  });
});

describe("UrlJourneySimulator — 재생", () => {
  let frames: Map<number, FrameRequestCallback>;
  let clock: number;

  beforeEach(() => {
    frames = new Map();
    clock = 1000;
    let nextId = 1;
    vi.spyOn(performance, "now").mockImplementation(() => clock);
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      frames.set(nextId, cb);
      return nextId++;
    });
    vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  type Wrapper = ReturnType<typeof mountSim>;
  const mountSim = () => mount(UrlJourneySimulator);
  const timeOf = (w: Wrapper) => Number(/t = (\d+)ms/.exec(w.find(sel("url-time")).text())![1]);

  /** 실제 시간 ms만큼 지난 뒤 프레임 하나를 그린다 */
  async function frame(w: Wrapper, ms: number): Promise<void> {
    clock += ms;
    const pending = [...frames.values()];
    frames.clear();
    for (const cb of pending) cb(clock);
    await w.vm.$nextTick();
  }

  async function playFor(w: Wrapper, ms: number, step = 50): Promise<void> {
    for (let passed = 0; passed < ms; passed += step) await frame(w, step);
  }

  it("1x는 7초에 전체 여정을 재생하고, 끝나면 멈춘 뒤 다시 누르면 처음부터 재생한다", async () => {
    const wrapper = mountSim();
    await wrapper.find(sel("url-play-btn")).trigger("click");
    expect(wrapper.find(sel("url-play-btn")).text()).toBe("일시정지");

    await playFor(wrapper, 3500);
    expect(Math.abs(timeOf(wrapper) - 175)).toBeLessThanOrEqual(1);

    await playFor(wrapper, 3600);
    expect(timeOf(wrapper)).toBe(350);
    expect(wrapper.find(sel("url-play-btn")).text()).toBe("▶ 재생");
    expect(frames.size).toBe(0);
    expect(wrapper.emitted("activity")?.at(-1)).toEqual([{ tick: 350, isFinished: true }]);

    await wrapper.find(sel("url-play-btn")).trigger("click");
    expect(timeOf(wrapper)).toBe(0);
    await playFor(wrapper, 1000);
    expect(Math.abs(timeOf(wrapper) - 50)).toBeLessThanOrEqual(1);
  });

  it("재생 중 배속을 바꾸면 그 시점부터 새 속도로 이어 간다", async () => {
    const wrapper = mountSim();
    await wrapper.find(sel("url-play-btn")).trigger("click");
    await playFor(wrapper, 2000);
    await wrapper.find(sel("url-speed-btn-2x")).trigger("click");
    await playFor(wrapper, 1000);
    expect(Math.abs(timeOf(wrapper) - 200)).toBeLessThanOrEqual(1);
  });

  it("탭을 떠나 프레임이 멈췄다 돌아와도 시간이 건너뛰지 않는다", async () => {
    const wrapper = mountSim();
    await wrapper.find(sel("url-play-btn")).trigger("click");
    await playFor(wrapper, 1000);
    const before = timeOf(wrapper);

    await frame(wrapper, 10_000);

    expect(timeOf(wrapper) - before).toBeLessThanOrEqual(5);
    expect(wrapper.find(sel("url-play-btn")).text()).toBe("일시정지");
  });

  it("계산에 쓰는 설정을 바꾸면 멈추고 t=0으로 돌아가고, 주소만 고치면 이어서 재생한다", async () => {
    const wrapper = mountSim();
    await wrapper.find(sel("url-play-btn")).trigger("click");
    await playFor(wrapper, 1000);

    await wrapper.find(sel("url-input")).setValue("https://campus.example/ok");
    expect(timeOf(wrapper)).toBeGreaterThan(40);
    expect(frames.size).toBe(1);

    await wrapper.find(sel("url-keep-alive")).setValue(true);
    expect(timeOf(wrapper)).toBe(0);
    expect(wrapper.find(sel("url-play-btn")).text()).toBe("▶ 재생");
    expect(frames.size).toBe(0);
  });

  it("재생 중 화면을 떠나면 예약한 프레임을 취소한다", async () => {
    const wrapper = mountSim();
    await wrapper.find(sel("url-play-btn")).trigger("click");
    await playFor(wrapper, 500);
    expect(frames.size).toBe(1);

    wrapper.unmount();

    expect(frames.size).toBe(0);
  });

  it("화면 읽기 안내는 단계가 바뀔 때·멈출 때·끝날 때만 바뀌고, 시각은 슬라이더가 알린다", async () => {
    const wrapper = mountSim();
    const live = () => wrapper.find(sel("url-live-region")).text();
    const heard = [live()];
    const listen = () => {
      if (live() !== heard.at(-1)) heard.push(live());
    };

    await wrapper.find(sel("url-play-btn")).trigger("click");
    for (let i = 0; i < 145; i++) {
      await frame(wrapper, 50);
      listen();
    }

    expect(heard).toEqual([
      "요청 1 DNS 조회 진행 중",
      "요청 1 TCP 3-way 진행 중",
      "요청 1 TLS 핸드셰이크 진행 중",
      "요청 1 HTTP 요청/응답 진행 중",
      "요청 2 TCP 3-way 진행 중",
      "요청 2 TLS 핸드셰이크 진행 중",
      "요청 2 HTTP 요청/응답 진행 중",
      "두 요청 완료. 총 350ms",
    ]);

    await wrapper.find(sel("url-play-btn")).trigger("click");
    await playFor(wrapper, 1100);
    await wrapper.find(sel("url-play-btn")).trigger("click");
    const t = timeOf(wrapper);
    expect(live()).toBe(`t=${t}ms에서 일시정지. 요청 1 TCP 3-way 진행 중`);
    expect(wrapper.find(sel("url-time-slider")).attributes("aria-valuetext")).toBe(
      `t=${t}ms, 요청 1 TCP 3-way 진행 중`,
    );
  });
});

describe("UrlJourneySimulator — 버튼 스타일 (Bootstrap과 겹친 결과)", () => {
  let styles: HTMLStyleElement;

  beforeEach(() => {
    const read = (path: string) => readFileSync(path, "utf8");
    const sfc = read("src/simulators/url_journey/ui/UrlJourneySimulator.vue");
    styles = document.createElement("style");
    styles.textContent = [
      read("node_modules/bootstrap/dist/css/bootstrap.min.css"),
      read("src/styles/tokens.css"),
      // 위에서 직접 넣은 파일을 가리키는 @import는 뺀다
      read("src/styles/main.css").replace(/^@import .*$/gm, ""),
      /<style scoped>([\s\S]*)<\/style>/.exec(sfc)![1],
    ].join("\n");
    document.head.append(styles);
  });

  afterEach(() => styles.remove());

  it("HTTPS를 끄면 골라 둔 TLS 버튼은 강조 배경 없이 테두리로만 보인다", async () => {
    const wrapper = mount(UrlJourneySimulator, { attachTo: document.body });
    const style = () => getComputedStyle(wrapper.find(sel("url-tls-1.3")).element);
    const activeBackground = style().backgroundColor;

    await wrapper.find(sel("url-https")).setValue(false);

    expect(style().backgroundColor).not.toBe(activeBackground);
    expect(style().opacity).toBe("1");
    expect(style().boxShadow).toContain("inset");
    wrapper.unmount();
  });

  it("재생 버튼과 TLS 버튼에 키보드 포커스 외곽선이 보인다", () => {
    const wrapper = mount(UrlJourneySimulator, { attachTo: document.body });
    for (const id of ["url-play-btn", "url-tls-1.3", "url-tls-1.2"]) {
      const el = wrapper.find(sel(id)).element as HTMLElement;
      el.focus();
      expect(el.matches(":focus-visible")).toBe(true);
      expect(getComputedStyle(el).outlineStyle).toBe("solid");
      expect(getComputedStyle(el).outlineWidth).toBe("2px");
    }
    wrapper.unmount();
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
