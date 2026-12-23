import { enableAutoUnmount, flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as conferenceApi from "@/api/conference";
import { SUBMISSION_TYPE_KEYS } from "@/api/conference";
import { SIMULATORS } from "@/simulators";
import { apiError, deferred, type AuthMode } from "@/views/S22-lounge/loungeTestUtils";

import SubmissionDetailView from "./SubmissionDetailView.vue";
import { makeSubmission, mountRoute } from "./submissionTestUtils";

vi.mock("@/api/conference", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/conference")>()),
  getSubmission: vi.fn(),
  likeSubmission: vi.fn(),
  unlikeSubmission: vi.fn(),
  deleteSubmission: vi.fn(),
}));

const api = vi.mocked(conferenceApi);

enableAutoUnmount(afterEach);
beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.restoreAllMocks());

const mountS28 = (auth: AuthMode = "anon", nickname?: string, path = "/conference/7") =>
  mountRoute(path, { detail: SubmissionDetailView }, auth, nickname);

describe("S28 제출물 상세", () => {
  it("제출한 설정으로 시뮬레이터를 열고, 바꿔 본 값은 되돌릴 수 있다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission());
    const { wrapper } = await mountS28();

    expect(wrapper.find("h1").text()).toBe("퀀텀 1의 함정");
    expect(wrapper.find("[data-testid='s28-abstract'] strong").text()).toBe("문맥 교환");
    expect(wrapper.find("[data-testid='s28-author']").attributes("href")).toBe(
      `/researchers/${encodeURIComponent("작성자")}`,
    );
    expect(wrapper.find("[data-testid='s28-discussion']").attributes("href")).toBe(
      "/lounge/posts/42",
    );

    const quantum = () => wrapper.find<HTMLInputElement>("[data-testid='quantum-input']");
    const reset = () => wrapper.find<HTMLButtonElement>("[data-testid='config-reset']");
    expect(quantum().element.value).toBe("1");
    expect(reset().element.disabled).toBe(true);

    await quantum().setValue(5);
    expect(reset().element.disabled).toBe(false);
    await reset().trigger("click");
    await flushPromises();
    expect(quantum().element.value).toBe("1");
    expect(reset().element.disabled).toBe(true);
  });

  it.each(SUBMISSION_TYPE_KEYS)("%s 제출물을 열면 바뀐 값이 없는 상태로 시작한다", async (key) => {
    api.getSubmission.mockResolvedValue(
      makeSubmission({ type_key: key, config: SIMULATORS[key].DEFAULT_CONFIG }),
    );
    const { wrapper } = await mountS28();
    expect(wrapper.find("[data-testid='unsupported-simulator']").exists()).toBe(false);
    expect(wrapper.find<HTMLButtonElement>("[data-testid='config-reset']").element.disabled).toBe(
      true,
    );
  });

  it("비로그인 좋아요는 보내지 않고 로그인을 안내한다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission());
    const { wrapper } = await mountS28();
    await wrapper.find("[data-testid='s28-like']").trigger("click");
    expect(api.likeSubmission).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='lounge-login-link']").attributes("href")).toBe(
      "/login?redirect=/conference/7",
    );
  });

  it("좋아요는 바로 반영하고, 응답 전에 또 눌러도 한 번만 보내며, 실패하면 되돌린다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission());
    const pending = deferred<conferenceApi.SubmissionLikeResult>();
    api.likeSubmission.mockReturnValue(pending.promise);
    const { wrapper } = await mountS28("user", "구경꾼");
    const like = wrapper.find("[data-testid='s28-like']");
    const count = () => wrapper.find("[data-testid='s28-like-count']").text();

    await like.trigger("click");
    await like.trigger("click");
    expect(count()).toBe("4");
    expect(api.likeSubmission).toHaveBeenCalledTimes(1);

    pending.reject(apiError(0, "NETWORK_ERROR"));
    await flushPromises();
    expect(count()).toBe("3");
    expect(like.attributes("aria-pressed")).toBe("false");
    expect(wrapper.find("[data-testid='s28-action-error']").text()).toContain("연결하지 못했어요");
  });

  it("반려된 내 제출물은 검수 의견과 수정·삭제를 보여 주고 좋아요는 없다", async () => {
    api.getSubmission.mockResolvedValue(
      makeSubmission({ status: "rejected", review_note: "설명이 짧아요.", post_id: null }),
    );
    api.deleteSubmission.mockResolvedValue();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const { wrapper, router } = await mountS28("user");

    expect(wrapper.find("[data-testid='s28-status']").text()).toContain("반려");
    expect(wrapper.find("[data-testid='s28-review-note']").text()).toContain("설명이 짧아요.");
    expect(wrapper.find("[data-testid='s28-edit']").attributes("href")).toBe(
      "/conference/submit?edit=7",
    );
    expect(wrapper.find("[data-testid='s28-like']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s28-discussion']").exists()).toBe(false);

    await wrapper.find("[data-testid='s28-delete']").trigger("click");
    expect(api.deleteSubmission).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    await wrapper.find("[data-testid='s28-delete']").trigger("click");
    await flushPromises();
    expect(api.deleteSubmission).toHaveBeenCalledWith(7);
    expect(router.currentRoute.value.fullPath).toBe("/my-lab?tab=submissions");
  });

  it("삭제하는 사이 채택되면 이유를 알리고 채택된 모습으로 바꾼다", async () => {
    api.getSubmission
      .mockResolvedValueOnce(makeSubmission({ status: "reviewing", post_id: null }))
      .mockResolvedValueOnce(makeSubmission());
    api.deleteSubmission.mockRejectedValue(apiError(409, "INVALID_STATE"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { wrapper } = await mountS28("user");
    await wrapper.find("[data-testid='s28-delete']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s28-action-error']").text()).toContain("채택돼서");
    expect(wrapper.find("[data-testid='s28-delete']").exists()).toBe(false);
  });

  it("채택된 내 제출물에는 수정·삭제가 없다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission());
    const { wrapper } = await mountS28("user");
    expect(wrapper.find("[data-testid='s28-edit']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s28-delete']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s28-status']").exists()).toBe(false);
  });

  it("404와 연결 실패를 나눠 보여 준다", async () => {
    api.getSubmission.mockRejectedValueOnce(apiError(404, "NOT_FOUND"));
    const missing = await mountS28();
    expect(missing.wrapper.find("[data-testid='s28-not-found']").exists()).toBe(true);

    api.getSubmission.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR"));
    const failed = await mountS28();
    expect(failed.wrapper.find("[data-testid='s28-error']").exists()).toBe(true);
  });

  it("늦게 온 앞 제출물 응답이 새 제출물을 덮지 않는다", async () => {
    const slow = deferred<conferenceApi.SubmissionDetail>();
    api.getSubmission
      .mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce(makeSubmission({ id: 8, title: "두 번째" }));
    const { wrapper, router } = await mountS28();
    await router.push("/conference/8");
    await flushPromises();
    slow.resolve(makeSubmission());
    await flushPromises();
    expect(wrapper.find("h1").text()).toBe("두 번째");
  });
});
