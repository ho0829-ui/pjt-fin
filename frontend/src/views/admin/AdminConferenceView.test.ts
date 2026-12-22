import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getAdminSubmissions, reviewSubmission } from "@/api/admin";
import { deferred, apiError } from "@/views/S22-lounge/loungeTestUtils";

import AdminConferenceView from "./AdminConferenceView.vue";
import { makeSubmission, mountAdmin } from "./adminTestUtils";

vi.mock("@/api/admin", async (original) => ({
  ...(await original<typeof import("@/api/admin")>()),
  getAdminSubmissions: vi.fn(),
  reviewSubmission: vi.fn(),
}));

const listMock = vi.mocked(getAdminSubmissions);
const reviewMock = vi.mocked(reviewSubmission);
const page = (...items: ReturnType<typeof makeSubmission>[]) => ({ items, nextCursor: null });

beforeEach(() => {
  listMock.mockReset().mockResolvedValue(page(makeSubmission()));
  reviewMock.mockReset();
});
afterEach(() => {
  document.body.innerHTML = "";
});

describe("관리자 틀", () => {
  it("관리자가 아니면 안내와 홈 버튼만 보이고 관리자 API를 부르지 않는다", async () => {
    for (const session of ["user", "anon"] as const) {
      const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference", session);
      expect(wrapper.get("[data-testid='admin-denied']").text()).toContain("관리자만 볼 수 있어요");
      expect(wrapper.get("[data-testid='admin-home']").attributes("href")).toBe("/campus");
      expect(wrapper.find("nav[aria-label='관리자 메뉴']").exists()).toBe(false);
      wrapper.unmount();
    }
    expect(listMock).not.toHaveBeenCalled();
  });

  it("세션을 확인하는 동안에는 거절 안내를 보이지 않는다", async () => {
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference", "checking");
    expect(wrapper.find("[data-testid='admin-checking']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='admin-denied']").exists()).toBe(false);
  });

  it("/admin은 메뉴의 첫 화면으로 간다", async () => {
    const { wrapper, router } = await mountAdmin(AdminConferenceView, "/admin");
    const first = wrapper.get("nav[aria-label='관리자 메뉴'] a");
    expect(router.currentRoute.value.path).toBe("/admin/conference");
    expect(first.attributes("href")).toBe("/admin/conference");
    expect(first.attributes("aria-current")).toBe("page");
  });
});

describe("A2 학회 검수", () => {
  it("한 번 확인한 뒤 본 시점의 updated_at과 함께 채택하고 토론 글 링크를 준다", async () => {
    reviewMock.mockResolvedValue(makeSubmission({ status: "accepted", post_id: 77 }));
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference");
    expect(wrapper.get("[data-testid='a2-item-5']").text()).toContain("퀀텀");

    await wrapper.get("[data-testid='a2-accept-5']").trigger("click");
    await flushPromises();
    expect(reviewMock).not.toHaveBeenCalled();
    expect(wrapper.get<HTMLDialogElement>("dialog").element.open).toBe(true);

    await wrapper.get("dialog form").trigger("submit");
    await flushPromises();
    expect(reviewMock).toHaveBeenCalledWith(5, {
      status: "accepted",
      review_note: "",
      expected_updated_at: "2026-12-22T03:00:00.123456Z",
    });
    expect(wrapper.find("[data-testid='a2-item-5']").exists()).toBe(false);
    expect(wrapper.get("[data-testid='a2-notice-post']").attributes("href")).toBe(
      "/lounge/posts/77",
    );
  });

  it("반려는 의견이 있어야 보내고, 보내는 중에 다시 눌러도 한 번만 보낸다", async () => {
    const pending = deferred<ReturnType<typeof makeSubmission>>();
    reviewMock.mockReturnValue(pending.promise);
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference");
    await wrapper.get("[data-testid='a2-reject-5']").trigger("click");
    await wrapper.get("[data-testid='a2-note']").setValue("   ");
    await wrapper.get("dialog form").trigger("submit");
    expect(wrapper.find("[data-testid='a2-note-error']").exists()).toBe(true);
    expect(reviewMock).not.toHaveBeenCalled();

    await wrapper.get("[data-testid='a2-note']").setValue("설명을 더 적어 주세요.");
    await wrapper.get("dialog form").trigger("submit");
    await wrapper.get("dialog form").trigger("submit");
    expect(reviewMock).toHaveBeenCalledTimes(1);
    pending.resolve(makeSubmission({ status: "rejected" }));
    await flushPromises();
    expect(wrapper.find("[data-testid='a2-item-5']").exists()).toBe(false);
  });

  it("이미 처리된 제출물(409)이면 이유를 알리고 목록을 새로 읽는다", async () => {
    reviewMock.mockRejectedValue(
      apiError(409, "INVALID_STATE", "검토 중인 제출물만 검수할 수 있어요."),
    );
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference");
    listMock.mockResolvedValue(page());
    await wrapper.get("[data-testid='a2-accept-5']").trigger("click");
    await wrapper.get("dialog form").trigger("submit");
    await flushPromises();
    expect(listMock).toHaveBeenCalledTimes(2);
    expect(wrapper.get("[data-testid='a2-notice']").text()).toContain("검토 중인 제출물만");
    expect(wrapper.get<HTMLDialogElement>("dialog").element.open).toBe(false);
  });

  it("연결이 끊기면 창과 쓰던 의견을 그대로 두고 이유를 보인다", async () => {
    reviewMock.mockRejectedValue(apiError(0, "NETWORK_ERROR"));
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference");
    await wrapper.get("[data-testid='a2-reject-5']").trigger("click");
    await wrapper.get("[data-testid='a2-note']").setValue("근거가 필요해요.");
    await wrapper.get("dialog form").trigger("submit");
    await flushPromises();
    expect(wrapper.get<HTMLDialogElement>("dialog").element.open).toBe(true);
    expect(wrapper.get("[data-testid='admin-dialog-error']").text()).toContain("연결하지 못했어요");
    expect(wrapper.get<HTMLTextAreaElement>("[data-testid='a2-note']").element.value).toBe(
      "근거가 필요해요.",
    );
  });

  it("탭을 바꾸면 늦게 온 앞 탭의 응답이 새 목록을 덮지 않는다", async () => {
    const slow = deferred<ReturnType<typeof page>>();
    listMock.mockReturnValueOnce(slow.promise);
    const { wrapper } = await mountAdmin(AdminConferenceView, "/admin/conference");
    listMock.mockResolvedValue(
      page(makeSubmission({ id: 9, status: "rejected", review_note: "근거 부족" })),
    );
    await wrapper.get("[data-testid='a2-tab-rejected']").trigger("click");
    await flushPromises();
    slow.resolve(page(makeSubmission()));
    await flushPromises();
    expect(listMock).toHaveBeenLastCalledWith({ status: "rejected", cursor: null });
    expect(wrapper.find("[data-testid='a2-item-9']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='a2-item-5']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='a2-accept-9']").exists()).toBe(false);
  });
});
