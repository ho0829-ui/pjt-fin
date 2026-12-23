import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import type { AuthUser } from "@/api/client";
import {
  getControlRoomMetrics,
  sendProbe,
  turnCacheOff,
  turnCacheOn,
  type ControlRoomMetrics,
} from "@/api/controlRoom";
import { ApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";

import ControlRoomView from "./ControlRoomView.vue";

vi.mock("@/api/controlRoom");

const getMetrics = vi.mocked(getControlRoomMetrics);
const off = vi.mocked(turnCacheOff);
const on = vi.mocked(turnCacheOn);
const probe = vi.mocked(sendProbe);

const START = Date.parse("2026-12-23T00:00:00Z");
const NETWORK_ERROR = new ApiError({ status: 0, code: "NETWORK_ERROR", message: "" });

type Cache = ControlRoomMetrics["cache"];

function metricsNow(cache: Partial<Cache> = {}, requests: number | null = 120): ControlRoomMetrics {
  return {
    generated_at: new Date().toISOString(),
    source: "redis_only",
    servers: { asgi: 2, celery_workers: null },
    traffic: { window_sec: 60, requests, rps: 2, p95_ms: 25, error_rate: 0 },
    realtime: { campus_online: 3, golden_bell_online: null },
    cache: {
      enabled: true,
      disabled_until: null,
      hit_rate: 0.9,
      toggle_available: true,
      ...cache,
    },
    ai: { mode: "mock", tokens_today: 1200, budget_tokens: 500000 },
    queues: null,
    golden_bell: { live_event_id: null, online: null, answers_per_sec: null, servers: null },
  };
}

function iso(ms: number): string {
  return new Date(ms).toISOString();
}

let hidden = false;
function setHidden(value: boolean): void {
  hidden = value;
  document.dispatchEvent(new Event("visibilitychange"));
}

let wrapper: VueWrapper;

async function mountView(role: "admin" | "user" | null = null) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)*", component: { template: "<i />" } }],
  });
  const pinia = createPinia();
  if (role) useAuthStore(pinia).me = { id: 1, role } as AuthUser;
  wrapper = mount(ControlRoomView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return wrapper;
}

const byId = (id: string) => wrapper.find(`[data-testid='${id}']`);

beforeEach(() => {
  vi.useFakeTimers({ now: START });
  vi.resetAllMocks();
  getMetrics.mockImplementation(() => Promise.resolve(metricsNow()));
  probe.mockResolvedValue();
  hidden = false;
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
});

afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("관제실 지표", () => {
  it("값을 보이고, 읽지 못한 값은 0이 아니라 알 수 없음으로 보인다", async () => {
    await mountView();
    const text = byId("s24-metrics").text();
    expect(text).toContain("120번");
    expect(text).toContain("25ms 이하");
    expect(text).toContain("1,200 / 500,000");
    expect(text).toMatch(/작업 \(Celery\)\s*알 수 없음/);
    expect(text).toMatch(/대기\s*알 수 없음/);
  });

  it("접속자 수는 지도가 실시간 연결을 열기 전까지 보이지 않는다", async () => {
    await mountView();
    expect(byId("s24-metrics").text()).not.toContain("접속자");
  });

  it("5초마다 읽고, 탭이 숨으면 멈췄다가 돌아오면 바로 읽는다", async () => {
    await mountView();
    expect(getMetrics).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(getMetrics).toHaveBeenCalledTimes(3);

    setHidden(true);
    await vi.advanceTimersByTimeAsync(30_000);
    expect(getMetrics).toHaveBeenCalledTimes(3);

    setHidden(false);
    expect(getMetrics).toHaveBeenCalledTimes(4);
  });

  it("떠난 뒤에는 읽지 않는다", async () => {
    await mountView();
    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(20_000);
    expect(getMetrics).toHaveBeenCalledTimes(1);
  });

  it("캐시를 바꾸는 중에 떠나면 응답이 와도 다시 읽지 않는다", async () => {
    await mountView("admin");
    let finish = (): void => {};
    off.mockReturnValue(
      new Promise((resolve) => {
        finish = () =>
          resolve({
            enabled: false,
            disabled_until: iso(START + 60_000),
            changed_at: iso(START),
          });
      }),
    );
    void byId("s24-toggle").trigger("click");
    wrapper.unmount();
    finish();
    await vi.advanceTimersByTimeAsync(70_000);
    expect(off).toHaveBeenCalledTimes(1);
    expect(getMetrics).toHaveBeenCalledTimes(1);
  });

  it("두 번 이어서 실패하면 마지막 값을 두고 끊겼다고 알리고, 다시 되면 지운다", async () => {
    await mountView();
    getMetrics.mockRejectedValue(NETWORK_ERROR);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(byId("s24-disconnected").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(byId("s24-disconnected").text()).toContain("연결이 끊겼어요");
    expect(byId("s24-metrics").classes()).toContain("is-stale");
    expect(byId("s24-metrics").text()).toContain("120번");

    getMetrics.mockImplementation(() => Promise.resolve(metricsNow({}, 7)));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(byId("s24-disconnected").exists()).toBe(false);
    expect(byId("s24-metrics").text()).toContain("7번");
  });

  it("처음부터 실패하면 오류와 다시 시도를 보이고, 다음 차례에 저절로 이어진다", async () => {
    getMetrics.mockRejectedValueOnce(NETWORK_ERROR);
    await mountView();
    expect(byId("s24-error").find("[data-testid='error-retry']").exists()).toBe(true);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(byId("s24-error").exists()).toBe(false);
    expect(byId("s24-metrics").exists()).toBe(true);
  });

  it("그래프는 받은 값이 쌓이면 선으로 잇고 최신 값을 글로도 알린다", async () => {
    await mountView();
    await vi.advanceTimersByTimeAsync(10_000);
    const p95 = wrapper.find("[role='img']");
    expect(p95.attributes("aria-label")).toContain("지금 25ms 이하");
    expect(p95.find("[data-testid='s24-line']").attributes("d")?.split("L")).toHaveLength(3);
  });
});

describe("캐시 끄기", () => {
  it.each([
    ["손님", null, true],
    ["일반 사용자", "user", true],
    ["시연 환경이 아닌 관리자", "admin", false],
  ] as const)("%s에게는 버튼을 보이지 않는다", async (_name, role, available) => {
    getMetrics.mockImplementation(() =>
      Promise.resolve(metricsNow({ toggle_available: available })),
    );
    await mountView(role);
    expect(byId("s24-probe").exists()).toBe(true);
    expect(byId("s24-toggle").exists()).toBe(false);
  });

  it("고른 시간만큼 한 번만 끄고, 남은 시간을 세고, 시간이 지나면 켜진 것으로 보인다", async () => {
    await mountView("admin");
    off.mockResolvedValue({
      enabled: false,
      changed_at: iso(START),
      disabled_until: iso(START + 10_000),
    });
    getMetrics.mockImplementation(() =>
      Promise.resolve(
        Date.now() < START + 10_000
          ? metricsNow({ enabled: false, disabled_until: iso(START + 10_000) })
          : metricsNow(),
      ),
    );
    await wrapper.findAll(".segment button")[0]!.trigger("click");
    void byId("s24-toggle").trigger("click");
    void byId("s24-toggle").trigger("click");
    await flushPromises();
    expect(off).toHaveBeenCalledExactlyOnceWith(10);
    expect(byId("s24-countdown").text()).toContain("10초");
    expect(byId("s24-toggle").text()).toBe("캐시 다시 켜기");

    await vi.advanceTimersByTimeAsync(4_000);
    expect(byId("s24-countdown").text()).toContain("6초");
    await vi.advanceTimersByTimeAsync(7_000);
    expect(byId("s24-countdown").exists()).toBe(false);
    expect(byId("s24-toggle").text()).toBe("캐시 끄기");
    expect(byId("s24-off-band").exists()).toBe(true);
  });

  it("끄기 전에 계산한 지표가 늦게 와도 끈 상태를 되돌리지 않는다", async () => {
    await mountView("admin");
    const stale = metricsNow();
    await vi.advanceTimersByTimeAsync(1_000);
    off.mockResolvedValue({
      enabled: false,
      changed_at: iso(START + 1_000),
      disabled_until: iso(START + 61_000),
    });
    getMetrics.mockResolvedValue(stale);
    await byId("s24-toggle").trigger("click");
    await flushPromises();
    expect(byId("s24-countdown").text()).toContain("60초");

    on.mockResolvedValue({ enabled: true, changed_at: iso(START + 2_000), disabled_until: null });
    await byId("s24-toggle").trigger("click");
    await flushPromises();
    expect(on).toHaveBeenCalledOnce();
    expect(byId("s24-countdown").exists()).toBe(false);
  });

  it.each([
    [401, "AUTH_REQUIRED", {}, "다시 로그인해 주세요"],
    [403, "FORBIDDEN", { reason: "demo_only" }, "시연 환경에서만"],
    [403, "FORBIDDEN", {}, "관리자만"],
    [429, "RATE_LIMITED", {}, "너무 자주"],
    [0, "NETWORK_ERROR", {}, "연결하지 못했어요"],
  ] as const)("%i %s은 이유를 알리고 켜진 채로 둔다", async (status, code, details, text) => {
    await mountView("admin");
    off.mockRejectedValue(new ApiError({ status, code, message: "", details }));
    await byId("s24-toggle").trigger("click");
    await flushPromises();
    expect(wrapper.find("[role='alert']").text()).toContain(text);
    expect(byId("s24-countdown").exists()).toBe(false);
  });
});

describe("요청 보내 보기", () => {
  /** 응답 하나에 `ms`가 걸리는 것처럼 답한다. */
  function answerIn(ms: number) {
    const load = { now: 0, max: 0 };
    probe.mockImplementation(async () => {
      load.now += 1;
      load.max = Math.max(load.max, load.now);
      await new Promise((resolve) => setTimeout(resolve, ms));
      load.now -= 1;
    });
    return load;
  }

  it("모두 30번, 동시에 3개까지 보내고 끝날 때까지 다시 눌리지 않는다", async () => {
    await mountView();
    const load = answerIn(20);
    await byId("s24-probe").trigger("click");
    await byId("s24-probe").trigger("click");
    expect(byId("s24-probe").attributes("aria-disabled")).toBe("true");
    await vi.advanceTimersByTimeAsync(400);
    expect(probe).toHaveBeenCalledTimes(30);
    expect(load.max).toBe(3);
    expect(byId("s24-probe").attributes("aria-disabled")).toBeUndefined();
    expect(byId("s24-result-on").text()).toContain("20ms");
    expect(byId("s24-result-off").exists()).toBe(false);
  });

  it("켰을 때와 껐을 때의 결과를 나란히 남기고 견준다", async () => {
    await mountView("admin");
    answerIn(10);
    await byId("s24-probe").trigger("click");
    await vi.advanceTimersByTimeAsync(200);

    const until = iso(Date.now() + 60_000);
    off.mockResolvedValue({ enabled: false, changed_at: iso(Date.now()), disabled_until: until });
    getMetrics.mockImplementation(() =>
      Promise.resolve(metricsNow({ enabled: false, disabled_until: until })),
    );
    await byId("s24-toggle").trigger("click");
    await flushPromises();
    answerIn(30);
    await byId("s24-probe").trigger("click");
    await vi.advanceTimersByTimeAsync(400);

    expect(byId("s24-result-on").text()).toContain("10ms");
    expect(byId("s24-result-off").text()).toContain("30ms");
    expect(byId("s24-probe-note").text()).toContain("3.0배");
  });

  it("보내는 동안 캐시가 바뀌면 비교에 넣지 않는다", async () => {
    await mountView();
    answerIn(10);
    getMetrics.mockImplementation(() =>
      Promise.resolve(metricsNow({ enabled: false, disabled_until: iso(START + 60_000) })),
    );
    await byId("s24-probe").trigger("click");
    await vi.advanceTimersByTimeAsync(200);
    expect(byId("s24-probe-note").text()).toContain("비교에는 넣지 않았어요");
    expect(byId("s24-result-on").text()).toContain("아직 안 쟀어요");
  });

  it("실패한 요청은 빼고 알리며, 모두 실패하면 결과를 남기지 않는다", async () => {
    await mountView();
    probe.mockRejectedValueOnce(NETWORK_ERROR);
    await byId("s24-probe").trigger("click");
    await flushPromises();
    expect(byId("s24-probe-note").text()).toContain("1번은 실패해서 뺐어요");

    probe.mockRejectedValue(NETWORK_ERROR);
    await byId("s24-probe").trigger("click");
    await flushPromises();
    expect(byId("s24-probe-note").text()).toContain("하나도 받지 못했어요");
  });
});
