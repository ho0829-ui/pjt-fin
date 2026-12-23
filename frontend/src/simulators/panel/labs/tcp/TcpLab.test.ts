import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { panelLabFor } from "@/simulators/panel/labs";

import TcpLab, { type TcpLabState } from "./TcpLab.vue";

type Wrapper = ReturnType<typeof mount>;
const get = (wrapper: Wrapper, id: string) => wrapper.get(`[data-testid='${id}']`);
const message = (wrapper: Wrapper) => get(wrapper, "tcp-message").text();

async function pass(wrapper: Wrapper, ms: number): Promise<void> {
  vi.advanceTimersByTime(ms);
  await wrapper.vm.$nextTick();
}

/** 말풍선에 이 문장이 뜰 때까지 흘려보낸다. */
async function until(wrapper: Wrapper, words: string): Promise<void> {
  for (let i = 0; i < 600; i++) {
    if (message(wrapper).includes(words)) return;
    await pass(wrapper, 100);
  }
  throw new Error(`'${words}'가 나오지 않았다: ${message(wrapper)}`);
}

/** 물을 때마다 차례대로 고른다. */
async function pick(wrapper: Wrapper, ...choices: string[]): Promise<void> {
  for (const choice of choices) {
    await until(wrapper, "몇 개를 보낼까요");
    await get(wrapper, `tcp-choice-${choice}`).trigger("click");
  }
}

describe("TcpLab", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("TCP 실험에만 이 무대가 열린다", () => {
    expect(panelLabFor("tcp-connection-and-congestion")).not.toBeNull();
    expect(panelLabFor("tls-handshake")).toBeNull();
  });

  it("SYN, SYN-ACK, ACK를 주고받은 다음에 첫 패킷을 보낸다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-play").trigger("click");
    expect(message(wrapper)).toMatch(/^SYN ·/);
    await pass(wrapper, 650);
    expect(message(wrapper)).toMatch(/^SYN-ACK ·/);
    await pass(wrapper, 650);
    expect(message(wrapper)).toMatch(/^ACK ·/);
    await pass(wrapper, 650);
    expect(message(wrapper)).toContain("1개만");
    wrapper.unmount();
  });

  it("직접 조절하다 넘치면 라우터 칸 수를 알게 되고, 끝나면 Reno와 견준다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-play").trigger("click");
    await pick(wrapper, "double", "double", "double");
    await until(wrapper, "8개 모두 도착");
    expect(get(wrapper, "tcp-slots-8").text()).toContain("?칸");

    await pick(wrapper, "more");
    await until(wrapper, "1개가 넘쳐서");
    expect(get(wrapper, "tcp-slots-8").text()).toContain("8칸");
    expect(get(wrapper, "tcp-slots-12").text()).toContain("?칸");
    await until(wrapper, "3 중복 ACK");
    expect(message(wrapper)).toContain("21번 주세요");

    await pick(wrapper, "half", "double", "same");
    await until(wrapper, "8 RTT 만에");
    expect(message(wrapper)).toContain("Reno(9 RTT)보다 빨라요");
    expect(get(wrapper, "tcp-records").text()).toContain("8 RTT");
    expect(get(wrapper, "tcp-discovery").text()).toContain("혼잡 제어");
    wrapper.unmount();
  });

  it("Reno는 9 RTT 동안 1개를 잃고, 그래프에 구간과 cwnd가 남는다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-player-RENO").trigger("click");
    await until(wrapper, "ACK 4개가 돌아왔어요. 다음엔 두 배로!");
    await until(wrapper, "ACK 8개가 돌아왔어요. 다음엔 하나만 더!");
    await until(wrapper, "9 RTT 만에 다 보냈어요. 1개 잃음");
    const chart = get(wrapper, "tcp-chart");
    expect(chart.findAll(".chart__bar strong").map((bar) => bar.text())).toEqual(
      [1, 2, 4, 8, 9, 4, 5, 6, 7].map(String),
    );
    expect(chart.findAll(".chart__phase").map((phase) => phase.text())).toEqual([
      "느린 시작",
      "혼잡 회피",
      "빠른 회복",
      "혼잡 회피",
    ]);
    expect(get(wrapper, "tcp-records").text()).toContain("Reno");
    wrapper.unmount();
  });

  it("받는 선반이 4칸이면 cwnd가 커져도 4개만 보내고 흐름 제어를 알린다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-rwnd-4").trigger("click");
    await get(wrapper, "tcp-player-RENO").trigger("click");
    await until(wrapper, "8개를 보내고 싶지만, 받는 쪽 선반이 4칸이라 4개만");
    await until(wrapper, "12 RTT 만에");
    expect(get(wrapper, "tcp-discovery").text()).toContain("흐름 제어");
    wrapper.unmount();
  });

  it("작은 선반에서 앞 번호를 잃으면 빈칸만큼만 다시 보내는 까닭을 알려 준다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-rwnd-4").trigger("click");
    await get(wrapper, "tcp-player-RENO").trigger("click");
    await until(wrapper, "4개를 한꺼번에");
    await get(wrapper, "tcp-trouble-drop").trigger("click");
    await until(wrapper, "잃은 8번부터 다시! 선반 자리가 모자라 1개만 보내요");
    wrapper.unmount();
  });

  it("방해를 먼저 고르고 Reno에 맡겨도 방해가 그대로 일어난다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-trouble-block").trigger("click");
    await get(wrapper, "tcp-player-RENO").trigger("click");
    expect(get(wrapper, "tcp-trouble-block").attributes("aria-pressed")).toBe("true");
    await until(wrapper, "길이 막혀서 1개가");
    wrapper.unmount();
  });

  it("길을 막으면 타임아웃이 나고 Reno는 cwnd 1부터 다시 시작한다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-player-RENO").trigger("click");
    await until(wrapper, "4개를 한꺼번에");
    await get(wrapper, "tcp-trouble-block").trigger("click");
    await until(wrapper, "길이 막혀서 8개가 모두");
    await until(wrapper, "타임아웃");
    await until(wrapper, "잃은 8번부터 다시, 1개를");
    await until(wrapper, "RTT 만에");
    expect(get(wrapper, "tcp-records").text()).toContain("Reno · 방해");
    wrapper.unmount();
  });

  it("받아 둔 상태로 다시 열면 하던 곳에서 멈춘 채 이어진다", async () => {
    const first = mount(TcpLab);
    await get(first, "tcp-slots-12").trigger("click");
    await get(first, "tcp-play").trigger("click");
    await pick(first, "double", "double");
    await until(first, "몇 개를 보낼까요");
    const state = (first.vm as unknown as { getLabState: () => TcpLabState }).getLabState();
    first.unmount();

    const second = mount(TcpLab, { props: { initialState: state } });
    expect(get(second, "tcp-slots-12").attributes("aria-pressed")).toBe("true");
    expect(get(second, "tcp-flow").text()).toContain("7 / 40");
    await pass(second, 5000);
    expect(second.find("[data-testid='tcp-choice-same']").exists()).toBe(false);

    await get(second, "tcp-play").trigger("click");
    await pick(second, "same");
    expect(message(second)).toBe("4개를 한꺼번에 보내요");
    second.unmount();
  });

  it("일시정지하면 그 장면에서 멈추고, 초기화하면 처음으로 돌아간다", async () => {
    const wrapper = mount(TcpLab);
    await get(wrapper, "tcp-player-RENO").trigger("click");
    await until(wrapper, "2개를 한꺼번에");
    await get(wrapper, "tcp-play").trigger("click");
    await pass(wrapper, 10_000);
    expect(message(wrapper)).toContain("2개를 한꺼번에");
    await get(wrapper, "tcp-play").trigger("click");
    await until(wrapper, "2개 모두 도착");

    await get(wrapper, "tcp-reset").trigger("click");
    expect(get(wrapper, "tcp-flow").text()).toContain("0 / 40");
    expect(wrapper.findAll(".chart__bar")).toHaveLength(0);
    expect(wrapper.emitted("activity")!.length).toBeGreaterThan(0);
    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
