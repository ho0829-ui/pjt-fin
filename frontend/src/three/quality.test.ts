import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  createFpsMonitor,
  DETECT_GPU_BENCHMARKS_URL,
  DETECT_GPU_TIMEOUT_MS,
  detectDeviceQuality,
  GPU_TIER_CACHE_KEY,
  pickQuality,
  unlistedGpuTier,
} from "./quality";

const appleBenchmarkJson = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), "../../public/detect-gpu/d-apple.json"),
  "utf8",
);

const UNMASKED_RENDERER_ENUM = 37446;

function mockWebGLRenderer(rendererName: string) {
  return vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    RENDERER: 7937,
    getExtension: (name: string) =>
      name === "WEBGL_debug_renderer_info"
        ? { UNMASKED_RENDERER_WEBGL: UNMASKED_RENDERER_ENUM }
        : null,
    getParameter: (param: number) =>
      param === UNMASKED_RENDERER_ENUM || param === 7937 ? rendererName : "",
  } as unknown as WebGLRenderingContext);
}

describe("pickQuality", () => {
  it("품질 단계 표의 모든 조건과 사용자 2D 우선, WebGL 미지원·detect-gpu 실패를 정확히 판별한다", () => {
    // 데스크톱 tier 3 -> high
    expect(pickQuality({ tier: 3, isMobile: false, webgl: true })).toBe("high");
    // 모바일 tier 3 -> medium
    expect(pickQuality({ tier: 3, isMobile: true, webgl: true })).toBe("medium");
    // tier 2 (데스크톱·모바일) -> medium
    expect(pickQuality({ tier: 2, isMobile: false, webgl: true })).toBe("medium");
    expect(pickQuality({ tier: 2, isMobile: true, webgl: true })).toBe("medium");
    // tier 1 -> low
    expect(pickQuality({ tier: 1, isMobile: false, webgl: true })).toBe("low");
    expect(pickQuality({ tier: 1, isMobile: true, webgl: true })).toBe("low");
    // tier 0 -> 2d
    expect(pickQuality({ tier: 0, isMobile: false, webgl: true })).toBe("2d");
    // WebGL 없음 -> 2d
    expect(pickQuality({ tier: 3, isMobile: false, webgl: false })).toBe("2d");
    // detect-gpu 실패(tier=null) -> 2d
    expect(pickQuality({ tier: null, isMobile: false, webgl: true })).toBe("2d");
    // 사용자 2D 선택 우선
    expect(pickQuality({ tier: 3, isMobile: false, webgl: true, userPref: "2d" })).toBe("2d");
    // 사용자 3D 선택이라도 tier 0 / WebGL 없음은 2d
    expect(pickQuality({ tier: 0, isMobile: false, webgl: true, userPref: "3d" })).toBe("2d");
    expect(pickQuality({ tier: 3, isMobile: false, webgl: false, userPref: "3d" })).toBe("2d");
  });
});

describe("detectDeviceQuality (실제 detect-gpu + fetch 모킹)", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("404 응답이면 2d로 폴백하고 sessionStorage에 캐시하지 않는다", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response("Not Found", {
        status: 404,
        headers: { "content-type": "text/plain" },
      }),
    );

    const res = await detectDeviceQuality({ isMobile: false });
    expect(res.quality).toBe("2d");
    expect(globalThis.fetch).toHaveBeenCalledWith(
      `${DETECT_GPU_BENCHMARKS_URL}/d-apple.json`,
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("본문이 정상 벤치마크 JSON이어도 상태가 ok가 아니거나 content-type이 JSON이 아니면 실패로 본다", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");

    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(appleBenchmarkJson, {
        status: 503,
        headers: { "content-type": "application/json" },
      }),
    );
    expect((await detectDeviceQuality({ isMobile: false })).quality).toBe("2d");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();

    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(appleBenchmarkJson, {
        status: 200,
        headers: { "content-type": "text/html; charset=utf-8" },
      }),
    );
    expect((await detectDeviceQuality({ isMobile: false })).quality).toBe("2d");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("SPA 폴백 HTML 200 응답이면 실패로 간주해 2d로 보내고 캐시하지 않는다", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response("<!doctype html><html><body>SPA</body></html>", {
        status: 200,
        headers: { "content-type": "text/html; charset=utf-8" },
      }),
    );

    const res = await detectDeviceQuality({ isMobile: false });
    expect(res.quality).toBe("2d");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("벤치마크 응답이 3초 동안 오지 않으면 시간 초과로 2d를 반환하고 늦은 응답도 캐시하지 않는다", async () => {
    vi.useFakeTimers();
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");

    let resolveLate!: (resp: Response) => void;
    globalThis.fetch = vi.fn().mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolveLate = resolve;
        }),
    );

    let settled = false;
    const pending = detectDeviceQuality({ isMobile: false }).then((value) => {
      settled = true;
      return value;
    });
    // 지시서 기준 3초를 숫자로 고정한다: 2.9초에는 아직 판별 중, 3초가 되면 2d.
    expect(DETECT_GPU_TIMEOUT_MS).toBe(3000);
    await vi.advanceTimersByTimeAsync(2900);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(100);
    const res = await pending;
    expect(res.quality).toBe("2d");
    expect(res.reason).toBe("detect-failed");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
    // 시간 초과 때 벤치마크 요청을 중단하고, 시간 제한 타이머도 남기지 않는다 (n3)
    const fetchInit = vi.mocked(globalThis.fetch).mock.calls[0]![1] as RequestInit;
    expect(fetchInit.signal?.aborted).toBe(true);
    expect(vi.getTimerCount()).toBe(0);

    // 시간 초과 뒤 늦게 도착한 응답은 무시되고 캐시되지 않는다.
    resolveLate(
      new Response(appleBenchmarkJson, {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    await vi.runAllTimersAsync();
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("정상 판별이 끝나면 3초 제한 타이머를 해제하고 요청을 중단하지 않는다 (n3)", async () => {
    vi.useFakeTimers();
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(appleBenchmarkJson, {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const res = await detectDeviceQuality({ isMobile: false });
    expect(res.quality).toBe("high");
    expect(vi.getTimerCount()).toBe(0);
    const fetchInit = vi.mocked(globalThis.fetch).mock.calls[0]![1] as RequestInit;
    expect(fetchInit.signal?.aborted).toBe(false);
  });

  it("벤치마크에 없는 GPU(Apple M5)는 자동 진입이면 2d, 명시적 3D 선택이면 medium이고 둘 다 캐시하지 않는다 (Must 2)", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M5, Unspecified Version)");
    globalThis.fetch = vi.fn().mockImplementation(
      async () =>
        new Response(appleBenchmarkJson, {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );

    const auto = await detectDeviceQuality({ isMobile: false, userPref: null });
    expect(auto).toMatchObject({ quality: "2d", tier: null, reason: "detect-failed" });
    expect(globalThis.fetch).toHaveBeenCalledWith(
      `${DETECT_GPU_BENCHMARKS_URL}/d-apple.json`,
      expect.anything(),
    );
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();

    const explicit = await detectDeviceQuality({ isMobile: false, userPref: "3d" });
    expect(explicit).toMatchObject({ quality: "medium", tier: null, reason: "detect-failed" });
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("판별 시간 초과·로드 실패여도 명시적 3D 선택이면 medium으로 연다 (Must 2)", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");

    globalThis.fetch = vi.fn().mockResolvedValue(new Response("Not Found", { status: 404 }));
    expect(await detectDeviceQuality({ isMobile: false, userPref: "3d" })).toMatchObject({
      quality: "medium",
      reason: "detect-failed",
    });

    vi.useFakeTimers();
    globalThis.fetch = vi.fn().mockImplementation(() => new Promise<Response>(() => {}));
    const pending = detectDeviceQuality({ isMobile: false, userPref: "3d" });
    await vi.advanceTimersByTimeAsync(3000);
    expect(await pending).toMatchObject({ quality: "medium", tier: null, reason: "detect-failed" });
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it("WebGL이 없으면 명시적 3D 선택이어도 2d이고 이유는 webgl-unsupported다 (Must 2)", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    globalThis.fetch = vi.fn();

    for (const userPref of [null, "3d"] as const) {
      const res = await detectDeviceQuality({ isMobile: false, userPref });
      expect(res).toMatchObject({ quality: "2d", reason: "webgl-unsupported" });
    }
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });

  it("알 수 없는 GPU(FALLBACK)이면 2d로 보내고 캐시하지 않는다", async () => {
    mockWebGLRenderer("Unknown Custom Software Renderer");
    globalThis.fetch = vi.fn();

    const res = await detectDeviceQuality({ isMobile: false });
    expect(res.quality).toBe("2d");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toBeNull();
  });

  it.each([
    ["ANGLE (NVIDIA, NVIDIA GeForce RTX 5060 (0x00002D05) Direct3D11 vs_5_0 ps_5_0, D3D11)", 3],
    ["ANGLE (AMD, AMD Radeon RX 9070 XT (0x00007550) Direct3D11 vs_5_0 ps_5_0, D3D11)", 3],
    ["ANGLE (Intel, Intel(R) Graphics (0x00007D41) Direct3D11 vs_5_0 ps_5_0, D3D11)", 2],
    ["ANGLE (AMD, AMD Radeon 890M Graphics (0x0000150E) Direct3D11 vs_5_0 ps_5_0, D3D11)", 2],
  ])("벤치마크 목록보다 새 그래픽 카드(%s)도 3D로 연다", async (renderer, tier) => {
    mockWebGLRenderer(renderer);
    globalThis.fetch = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify(["5.0.0"]), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );

    const res = await detectDeviceQuality({ isMobile: false });
    expect(res).toMatchObject({ quality: tier === 3 ? "high" : "medium", tier });
    // 다음 화면에서는 다시 묻지 않는다
    await detectDeviceQuality({ isMobile: false });
    expect(JSON.parse(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)!)).toMatchObject({ tier });
  });

  it("소프트웨어 렌더러는 이름이 그럴듯해도 2D로 보낸다", () => {
    expect(unlistedGpuTier("Google SwiftShader Radeon RX 9070")).toBeNull();
    expect(unlistedGpuTier("Microsoft Basic Render Driver")).toBeNull();
    expect(unlistedGpuTier(undefined)).toBeNull();
  });

  it("정상 tier 3 벤치마크는 high를 반환하고 s12-gpu-tier:v2에 캐시해 재사용한다", async () => {
    mockWebGLRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(appleBenchmarkJson, {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const first = await detectDeviceQuality({ isMobile: false });
    expect(first.quality).toBe("high");
    expect(first.tier).toBe(3);
    expect(GPU_TIER_CACHE_KEY).toBe("s12-gpu-tier:v2");
    expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toContain('"tier":3');

    const second = await detectDeviceQuality({ isMobile: false });
    expect(second.quality).toBe("high");
    expect(globalThis.fetch).toHaveBeenCalledTimes(1);
  });
});

describe("createFpsMonitor", () => {
  function simulateSeconds(
    monitor: ReturnType<typeof createFpsMonitor>,
    startMs: number,
    seconds: number,
    fps: number,
  ): number {
    const totalFrames = Math.round(fps * seconds);
    const step = (seconds * 1000) / totalFrames;
    let t = startMs;
    for (let i = 1; i <= totalFrames; i += 1) {
      t = startMs + i * step;
      monitor.recordFrame(t);
    }
    return t;
  }

  it("데스크톱 5초 평균 50fps 미만이면 한 단계씩 최대 2번 하향하고, low에서 25fps 미만일 때만 2D 제안을 1회 호출한다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D,
    });

    // 기준 시각 + 1초 셰이더 워밍업 구간
    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60);

    // 1구간: 60fps 정상 -> 하향 없음
    now = simulateSeconds(monitor, now, 5, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 2구간: 30fps 미달 -> high -> medium (1차 하향)
    now = simulateSeconds(monitor, now, 5, 30);
    expect(onDowngrade).toHaveBeenCalledTimes(1);
    expect(onDowngrade).toHaveBeenLastCalledWith("medium");
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 3구간: 30fps 미달 -> medium -> low (2차 하향)
    now = simulateSeconds(monitor, now, 5, 30);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onDowngrade).toHaveBeenLastCalledWith("low");
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 4구간: low에서 30fps 상한 유지 -> 제안 없음
    now = simulateSeconds(monitor, now, 5, 30);
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 5구간: low에서도 20fps 미달(<25) -> 2D 제안 1회
    now = simulateSeconds(monitor, now, 5, 20);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);

    // 6구간: 계속 미달이어도 2D 제안은 중복 호출하지 않음
    simulateSeconds(monitor, now, 5, 20);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);
    expect(monitor.getState()).toEqual({
      quality: "low",
      downgrades: 2,
      suggested2D: true,
    });
  });

  it("60fps 2초 → 30초 간격(숨은 탭) → 60fps 10초이면 하향이 없다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D,
    });

    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    now = simulateSeconds(monitor, now, 2, 60); // 60fps 2초
    now += 30_000; // 30초 숨은 탭 정지
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 10, 60); // 복귀 후 60fps 10초

    expect(onDowngrade).not.toHaveBeenCalled();
    expect(onSuggest2D).not.toHaveBeenCalled();
  });

  it("visibilitychange hidden(reset) → visible 뒤 정상 fps이면 하향이 없다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D,
    });

    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    // 탭을 숨기기 직전 4.5초는 느렸다(30fps). reset이 없으면 이 창이 그대로 판정돼 하향된다.
    now = simulateSeconds(monitor, now, 4.5, 30);
    monitor.reset(); // hidden 시 창 초기화
    now += 400; // 500ms 미만 짧은 전환이라도 reset으로 창 폐기
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 6, 60);

    expect(onDowngrade).not.toHaveBeenCalled();
    expect(onSuggest2D).not.toHaveBeenCalled();
    expect(monitor.getState().quality).toBe("high");
  });

  it("데스크톱 low 30fps이면 제안이 없고, 20fps이면 제안이 1회 있다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "low",
      onDowngrade,
      onSuggest2D,
    });

    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 30); // 워밍업
    now = simulateSeconds(monitor, now, 10, 30);
    expect(onSuggest2D).not.toHaveBeenCalled();

    simulateSeconds(monitor, now, 5, 20);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);
    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("데스크톱 high 45fps이면 하향이 일어나고, 55fps이면 일어나지 않는다 (목표 50 고정, M27)", () => {
    const onDowngrade45 = vi.fn();
    const monitor45 = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade: onDowngrade45,
      onSuggest2D: vi.fn(),
    });
    let t1 = 0;
    monitor45.recordFrame(t1);
    t1 = simulateSeconds(monitor45, t1, 1, 45);
    simulateSeconds(monitor45, t1, 5, 45);
    expect(onDowngrade45).toHaveBeenCalledTimes(1);
    expect(onDowngrade45).toHaveBeenCalledWith("medium");

    const onDowngrade55 = vi.fn();
    const monitor55 = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade: onDowngrade55,
      onSuggest2D: vi.fn(),
    });
    let t2 = 0;
    monitor55.recordFrame(t2);
    t2 = simulateSeconds(monitor55, t2, 1, 55);
    simulateSeconds(monitor55, t2, 10, 55);
    expect(onDowngrade55).not.toHaveBeenCalled();
  });

  it("첫 프레임이 1.2초 늦고 이후 60fps이면 하향이 없다", () => {
    const onDowngrade = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D: vi.fn(),
    });

    monitor.recordFrame(0);
    monitor.recordFrame(1200); // 1.2초 셰이더 컴파일 지연
    simulateSeconds(monitor, 1200, 6, 60);

    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("low 목표는 정확히 25fps다: low 27fps면 제안이 없고 24fps면 제안한다 (N11)", () => {
    for (const [fps, expected] of [
      [27, 0],
      [24, 1],
    ] as const) {
      const onSuggest2D = vi.fn();
      const monitor = createFpsMonitor({
        isMobile: false,
        initialQuality: "low",
        onDowngrade: vi.fn(),
        onSuggest2D,
      });
      monitor.recordFrame(0);
      const t = simulateSeconds(monitor, 0, 1, fps);
      simulateSeconds(monitor, t, 10, fps);
      expect(onSuggest2D).toHaveBeenCalledTimes(expected);
    }
  });

  it("단발 1.5초 간격(500ms 초과)은 창을 버려 하향하지 않는다 (N7)", () => {
    const onDowngrade = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D: vi.fn(),
    });
    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    now = simulateSeconds(monitor, now, 3.5, 60);
    now += 1500; // 단발 1.5초 멈춤
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 10, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("긴 간격(2초)이 2회 연속이어도 아직 창 리셋으로 처리해 하향하지 않는다 (m2 경계)", () => {
    const onDowngrade = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D: vi.fn(),
    });
    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    now = simulateSeconds(monitor, now, 2, 60);
    now += 2000;
    monitor.recordFrame(now);
    now += 2000;
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 10, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("떨어져 있는 단발 긴 간격(3초)이 3번 있어도 사이에 정상 프레임이 있으면 연속으로 세지 않는다 (m2)", () => {
    const onDowngrade = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D: vi.fn(),
    });
    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    for (let i = 0; i < 3; i += 1) {
      now = simulateSeconds(monitor, now, 1, 60);
      now += 3000;
      monitor.recordFrame(now);
    }
    simulateSeconds(monitor, now, 10, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("reset()은 긴 간격 연속 횟수도 지운다: 긴 간격 2회 → 숨김 reset → 단발 3초 간격 뒤 60fps면 하향 없음 (m2)", () => {
    const onDowngrade = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D: vi.fn(),
    });
    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 60); // 워밍업
    now = simulateSeconds(monitor, now, 1, 60);
    now += 800;
    monitor.recordFrame(now);
    now += 800;
    monitor.recordFrame(now);
    monitor.reset();
    now += 16;
    monitor.recordFrame(now); // 복귀 첫 프레임
    now += 3000;
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 10, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
  });

  it("high 1.5fps로 60초 동안 꾸준히 느리면 2번 하향한 뒤 2D를 제안한다 (m2)", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D,
    });
    monitor.recordFrame(0);
    simulateSeconds(monitor, 0, 60, 1.5);
    expect(onDowngrade.mock.calls.map(([q]) => q)).toEqual(["medium", "low"]);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);
  });

  it("모바일은 목표 25fps 기준으로 판별한다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: true,
      initialQuality: "medium",
      onDowngrade,
      onSuggest2D,
    });

    let now = 0;
    monitor.recordFrame(now);
    now = simulateSeconds(monitor, now, 1, 30); // 워밍업
    // 5초 동안 30fps -> 모바일 목표(25) 충족, 하향 없음
    now = simulateSeconds(monitor, now, 5, 30);
    expect(onDowngrade).not.toHaveBeenCalled();

    // 다음 5초 동안 15fps -> medium -> low 하향
    simulateSeconds(monitor, now, 5, 15);
    expect(onDowngrade).toHaveBeenCalledWith("low");
  });
});
