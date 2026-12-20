import { beforeEach, describe, expect, it, vi } from "vitest";

import * as detectGpu from "detect-gpu";

import {
  createFpsMonitor,
  DETECT_GPU_BENCHMARKS_URL,
  detectDeviceQuality,
  GPU_TIER_CACHE_KEY,
  pickQuality,
} from "./quality";

vi.mock("detect-gpu", () => ({
  getGPUTier: vi.fn(),
}));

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

describe("detectDeviceQuality", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
  });

  it("자체 호스팅 /detect-gpu 경로로 판별하고 sessionStorage에 캐시하며 실패 시 2d로 폴백한다", async () => {
    const getContextSpy = vi
      .spyOn(HTMLCanvasElement.prototype, "getContext")
      .mockReturnValue({ getExtension: () => null } as unknown as WebGLRenderingContext);

    try {
      vi.mocked(detectGpu.getGPUTier).mockResolvedValueOnce({
        tier: 3,
        type: "BENCHMARK",
        isMobile: false,
        gpu: "apple m2",
      });

      const first = await detectDeviceQuality({ isMobile: false });
      expect(first.quality).toBe("high");
      expect(detectGpu.getGPUTier).toHaveBeenCalledWith({
        benchmarksURL: DETECT_GPU_BENCHMARKS_URL,
      });
      expect(window.sessionStorage.getItem(GPU_TIER_CACHE_KEY)).toContain('"tier":3');

      // 두 번째 호출은 sessionStorage 캐시를 재사용한다
      const second = await detectDeviceQuality({ isMobile: false });
      expect(second.quality).toBe("high");
      expect(detectGpu.getGPUTier).toHaveBeenCalledTimes(1);

      // 캐시가 없고 detect-gpu 호출이 실패하면 2d로 폴백한다
      window.sessionStorage.clear();
      vi.mocked(detectGpu.getGPUTier).mockRejectedValueOnce(new Error("benchmark load failed"));
      const failed = await detectDeviceQuality({ isMobile: false });
      expect(failed.quality).toBe("2d");
    } finally {
      getContextSpy.mockRestore();
    }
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
    now = simulateSeconds(monitor, now, 4, 60);
    monitor.reset(); // hidden 시 창 초기화
    now += 400; // 500ms 미만 짧은 전환이라도 reset으로 창 폐기
    monitor.recordFrame(now);
    simulateSeconds(monitor, now, 6, 60);

    expect(onDowngrade).not.toHaveBeenCalled();
    expect(onSuggest2D).not.toHaveBeenCalled();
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
