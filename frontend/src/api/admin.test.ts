import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createGbEvent,
  getAdminGbEvents,
  getAdminSubmissions,
  getGbQuestionPool,
  reviewSubmission,
  startContentSync,
} from "./admin";
import { apiClient } from "./client";

const ok = (data: unknown, meta: Record<string, unknown> = {}) => ({
  status: 200,
  headers: {},
  data: { data, meta },
});

describe("관리자 API", () => {
  const get = vi.spyOn(apiClient, "get");
  const post = vi.spyOn(apiClient, "post");
  const patch = vi.spyOn(apiClient, "patch");

  beforeEach(() => {
    get.mockReset();
    post.mockReset();
    patch.mockReset();
  });

  it("목록은 필요한 값만 보내고 다음 커서를 꺼낸다", async () => {
    get.mockResolvedValue(ok({ submissions: [] }, { next_cursor: "abc" }));
    await expect(getAdminSubmissions({ status: "reviewing" })).resolves.toEqual({
      items: [],
      nextCursor: "abc",
    });
    expect(get).toHaveBeenLastCalledWith("/admin/submissions", { params: { status: "reviewing" } });

    get.mockResolvedValue(ok({ events: [] }, { next_cursor: null }));
    await expect(getAdminGbEvents("c1")).resolves.toEqual({ items: [], nextCursor: null });
    expect(get).toHaveBeenLastCalledWith("/admin/golden-bell/events", { params: { cursor: "c1" } });

    get.mockResolvedValue(ok({ questions: [] }));
    await getGbQuestionPool({ building: "os", cursor: null });
    expect(get).toHaveBeenLastCalledWith("/admin/golden-bell/questions", {
      params: { building_slug: "os" },
    });
  });

  it("검수·동기화·회차 만들기는 정해진 주소와 내용으로 보낸다", async () => {
    patch.mockResolvedValue(ok({ id: 5 }));
    await reviewSubmission(5, { status: "rejected", review_note: "근거 부족" });
    expect(patch).toHaveBeenCalledWith("/admin/submissions/5", {
      status: "rejected",
      review_note: "근거 부족",
    });

    post.mockResolvedValue(ok({ message_id: "m1" }));
    await startContentSync();
    expect(post).toHaveBeenLastCalledWith("/admin/content/sync", { force: false });

    const payload = {
      title: "t",
      scheduled_at: "2026-12-24T05:00:00.000Z",
      time_limit_sec: 15,
      question_ids: [3, 1],
    };
    await createGbEvent(payload);
    expect(post).toHaveBeenLastCalledWith("/admin/golden-bell/events", payload);
  });
});
