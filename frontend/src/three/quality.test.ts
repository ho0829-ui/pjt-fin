import { beforeEach, describe, expect, it, vi } from "vitest";

import * as detectGpu from "detect-gpu";

import {
  createFpsMonitor,
  DETECT_GPU_BENCHMARKS_URL,
  detectDeviceQuality,
  FPS_WINDOW_MS,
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
  it("데스크톱 5초 평균 50fps 미만이면 한 단계씩 최대 2번 하향하고, 그 뒤에는 2D 제안만 1회 호출한다", () => {
    const onDowngrade = vi.fn();
    const onSuggest2D = vi.fn();
    const monitor = createFpsMonitor({
      isMobile: false,
      initialQuality: "high",
      onDowngrade,
      onSuggest2D,
    });

    const simulate5s = (startMs: number, fps: number): number => {
      const totalFrames = Math.round((fps * FPS_WINDOW_MS) / 1000);
      const step = FPS_WINDOW_MS / totalFrames;
      let t = startMs;
      for (let i = 1; i <= totalFrames; i += 1) {
        t = startMs + i * step;
        monitor.recordFrame(t);
      }
      return t;
    };

    // 기준 시각 시작
    let now = 0;
    monitor.recordFrame(now);

    // 1구간: 60fps 정상 -> 하향 없음
    now = simulate5s(now, 60);
    expect(onDowngrade).not.toHaveBeenCalled();
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 2구간: 30fps 미달 -> high -> medium (1차 하향)
    now = simulate5s(now, 30);
    expect(onDowngrade).toHaveBeenCalledTimes(1);
    expect(onDowngrade).toHaveBeenLastCalledWith("medium");
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 3구간: 30fps 미달 -> medium -> low (2차 하향)
    now = simulate5s(now, 30);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onDowngrade).toHaveBeenLastCalledWith("low");
    expect(onSuggest2D).not.toHaveBeenCalled();

    // 4구간: low에서도 20fps 미달 -> 더 하향하지 않고 2D 제안 1회
    now = simulate5s(now, 20);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);

    // 5구간: 계속 미달이어도 2D 제안은 중복 호출하지 않음
    simulate5s(now, 20);
    expect(onDowngrade).toHaveBeenCalledTimes(2);
    expect(onSuggest2D).toHaveBeenCalledTimes(1);
    expect(monitor.getState()).toEqual({
      quality: "low",
      downgrades: 2,
      suggested2D: true,
    });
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

    monitor.recordFrame(0);
    // 5초 동안 30fps -> 모바일 목표(25) 충족, 하향 없음
    for (let i = 1; i <= 150; i += 1) {
      monitor.recordFrame((i * FPS_WINDOW_MS) / 150);
    }
    expect(onDowngrade).not.toHaveBeenCalled();

    // 다음 5초 동안 15fps -> medium -> low 하향
    for (let i = 1; i <= 75; i += 1) {
      monitor.recordFrame(FPS_WINDOW_MS + (i * FPS_WINDOW_MS) / 75);
    }
    expect(onDowngrade).toHaveBeenCalledWith("low");
  });
});
