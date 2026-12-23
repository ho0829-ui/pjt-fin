import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./client";
import { getControlRoomMetrics, turnCacheOff, turnCacheOn } from "./controlRoom";

describe("관제실 API", () => {
  const get = vi.spyOn(apiClient, "get");
  const put = vi.spyOn(apiClient, "put");

  beforeEach(() => {
    get.mockReset();
    put.mockReset();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("지표는 브라우저에 남은 사본을 쓰지 않고 읽는다", async () => {
    get.mockResolvedValue({ status: 200, headers: {}, data: { data: { source: "redis_only" } } });
    await expect(getControlRoomMetrics()).resolves.toEqual({ source: "redis_only" });
    expect(get).toHaveBeenLastCalledWith(
      "/control-room/metrics",
      expect.objectContaining({ headers: { "Cache-Control": "no-cache" } }),
    );
  });

  it("끌 때만 시간을 보낸다", async () => {
    const state = { enabled: false, disabled_until: "x", changed_at: "y" };
    put.mockResolvedValue({ status: 200, headers: {}, data: { data: state, meta: {} } });

    await expect(turnCacheOff(60)).resolves.toEqual(state);
    expect(put).toHaveBeenLastCalledWith("/control-room/cache", {
      cache_enabled: false,
      duration_sec: 60,
    });

    await turnCacheOn();
    expect(put).toHaveBeenLastCalledWith("/control-room/cache", { cache_enabled: true });
  });
});
