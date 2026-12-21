import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as conferenceApi from "@/api/conference";
import { ApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";

import ConferenceGalleryView from "./ConferenceGalleryView.vue";
import { abstractExcerpt, buildGalleryQuery, parseSort, parseType } from "./galleryQuery";

vi.mock("@/api/conference", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/conference")>();
  return {
    ...actual,
    getGallerySubmissions: vi.fn(),
    likeSubmission: vi.fn(),
    unlikeSubmission: vi.fn(),
  };
});

const api = vi.mocked(conferenceApi);

function makeItem(
  id: number,
  overrides: Partial<conferenceApi.SubmissionGalleryItem> = {},
): conferenceApi.SubmissionGalleryItem {
  return {
    id,
    title: `제출물 ${id}`,
    abstract: "요약",
    type_key: "cpu_scheduler",
    author: { nickname: "커널탐험가" },
    like_count: 3,
    liked_by_me: false,
    created_at: "2026-12-20T00:00:00Z",
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

async function mountS23(path = "/conference", options: { authenticated?: boolean } = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  if (options.authenticated) {
    useAuthStore().setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "s23@example.com",
        nickname: "학회테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  }
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/conference", name: "S23", component: ConferenceGalleryView },
      { path: "/conference/submit", name: "S29", component: stub },
      { path: "/conference/:id", name: "S28", component: stub },
      { path: "/researchers/:nickname", name: "S30", component: stub },
      { path: "/login", name: "S02", component: stub },
    ],
  });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(ConferenceGalleryView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

describe("galleryQuery helpers", () => {
  it("parses sort/type with safe defaults and omits defaults from the URL", () => {
    expect(parseSort({ sort: "likes" })).toBe("likes");
    expect(parseSort({ sort: "weird" })).toBe("latest");
    expect(parseType({ type: "hash_table" })).toBe("hash_table");
    expect(parseType({ type: "panel" })).toBeNull();
    expect(buildGalleryQuery("latest", null)).toEqual({});
    expect(buildGalleryQuery("likes", "db_index")).toEqual({ sort: "likes", type: "db_index" });
  });

  it("cuts long abstracts", () => {
    expect(abstractExcerpt("가".repeat(130))).toHaveLength(121);
    expect(abstractExcerpt("짧음")).toBe("짧음");
  });
});

describe("S23 ConferenceGalleryView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getGallerySubmissions.mockResolvedValue({ submissions: [makeItem(1)], nextCursor: null });
  });

  it("syncs sort and filter with the request and the URL", async () => {
    const { wrapper, router } = await mountS23();
    expect(api.getGallerySubmissions).toHaveBeenLastCalledWith({ sort: "latest", typeKey: null });

    await wrapper.find("[data-testid='s23-sort-likes']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ sort: "likes" });
    expect(api.getGallerySubmissions).toHaveBeenLastCalledWith({ sort: "likes", typeKey: null });

    await wrapper.find("[data-testid='s23-filter-url_journey']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ sort: "likes", type: "url_journey" });
    expect(api.getGallerySubmissions).toHaveBeenLastCalledWith({
      sort: "likes",
      typeKey: "url_journey",
    });
    expect(wrapper.find("[data-testid='s23-filter-url_journey']").attributes("aria-pressed")).toBe(
      "true",
    );
  });

  it("restores sort and filter from the URL on reload", async () => {
    const { wrapper } = await mountS23("/conference?sort=likes&type=db_index");
    expect(api.getGallerySubmissions).toHaveBeenCalledWith({ sort: "likes", typeKey: "db_index" });
    expect(wrapper.find("[data-testid='s23-sort-likes']").attributes("aria-pressed")).toBe("true");
  });

  it("loads the next page with the cursor and hides the button at the end", async () => {
    api.getGallerySubmissions
      .mockResolvedValueOnce({ submissions: [makeItem(1)], nextCursor: "c1" })
      .mockResolvedValueOnce({ submissions: [makeItem(2)], nextCursor: null });
    const { wrapper } = await mountS23("/conference?sort=likes");

    await wrapper.find("[data-testid='s23-more']").trigger("click");
    await flushPromises();
    expect(api.getGallerySubmissions).toHaveBeenLastCalledWith({
      sort: "likes",
      typeKey: null,
      cursor: "c1",
    });
    expect(wrapper.find("[data-testid='s23-card-2']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s23-more']").exists()).toBe(false);
  });

  it("keeps loaded cards and offers retry when the next page fails", async () => {
    api.getGallerySubmissions
      .mockResolvedValueOnce({ submissions: [makeItem(1)], nextCursor: "c1" })
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }));
    const { wrapper } = await mountS23();
    await wrapper.find("[data-testid='s23-more']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s23-card-1']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s23-more-error']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s23-more']").text()).toBe("다시 시도");
  });

  it("likes optimistically and applies the server count", async () => {
    const pending = deferred<conferenceApi.SubmissionLikeResult>();
    api.likeSubmission.mockReturnValueOnce(pending.promise);
    const { wrapper } = await mountS23("/conference", { authenticated: true });

    const btn = () => wrapper.find("[data-testid='s23-like-1']");
    await btn().trigger("click");
    expect(btn().attributes("aria-pressed")).toBe("true");
    expect(btn().text()).toContain("4");

    // 진행 중 중복 클릭은 무시
    await btn().trigger("click");
    expect(api.likeSubmission).toHaveBeenCalledTimes(1);
    expect(api.unlikeSubmission).not.toHaveBeenCalled();

    pending.resolve({ liked: true, like_count: 9 });
    await flushPromises();
    expect(btn().text()).toContain("9");
  });

  it("unlikes and rolls back with a notice when the request fails", async () => {
    api.getGallerySubmissions.mockResolvedValue({
      submissions: [makeItem(1, { liked_by_me: true, like_count: 5 })],
      nextCursor: null,
    });
    api.unlikeSubmission.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }),
    );
    const { wrapper } = await mountS23("/conference", { authenticated: true });

    await wrapper.find("[data-testid='s23-like-1']").trigger("click");
    await flushPromises();
    expect(api.unlikeSubmission).toHaveBeenCalledWith(1);
    const btn = wrapper.find("[data-testid='s23-like-1']");
    expect(btn.attributes("aria-pressed")).toBe("true");
    expect(btn.text()).toContain("5");
    expect(wrapper.find("[data-testid='s23-notice']").text()).toContain("반영하지 못했어요");
  });

  it("asks anonymous users to log in instead of liking or submitting", async () => {
    const { wrapper, router } = await mountS23();

    await wrapper.find("[data-testid='s23-like-1']").trigger("click");
    expect(api.likeSubmission).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='s23-notice']").text()).toContain("로그인하면 좋아요");
    expect(wrapper.find("[data-testid='s23-login-link']").attributes("href")).toBe(
      "/login?redirect=/conference",
    );

    await wrapper.find("[data-testid='s23-submit']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/conference");
    expect(wrapper.find("[data-testid='s23-login-link']").attributes("href")).toBe(
      "/login?redirect=/conference/submit",
    );
  });

  it("sends logged-in users to the submit screen", async () => {
    const { wrapper, router } = await mountS23("/conference", { authenticated: true });
    await wrapper.find("[data-testid='s23-submit']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/conference/submit");
  });

  it("shows the empty state with a submit button", async () => {
    api.getGallerySubmissions.mockResolvedValue({ submissions: [], nextCursor: null });
    const { wrapper } = await mountS23();
    expect(wrapper.find("[data-testid='s23-empty']").text()).toContain("아직 채택된 실험이 없어요");
    expect(wrapper.find("[data-testid='s23-empty-submit']").exists()).toBe(true);
  });

  it("shows an error and retries", async () => {
    api.getGallerySubmissions
      .mockRejectedValueOnce(
        new ApiError({ status: 503, code: "SERVICE_UNAVAILABLE", message: "x" }),
      )
      .mockResolvedValueOnce({ submissions: [makeItem(7)], nextCursor: null });
    const { wrapper } = await mountS23();
    expect(wrapper.find("[data-testid='s23-error']").exists()).toBe(true);

    await wrapper.find("[data-testid='s23-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s23-card-7']").exists()).toBe(true);
  });

  it("links cards to the detail page and authors to their profile", async () => {
    api.getGallerySubmissions.mockResolvedValue({
      submissions: [makeItem(3, { author: { nickname: "해시 요리사" }, type_key: "hash_table" })],
      nextCursor: null,
    });
    const { wrapper } = await mountS23();
    expect(wrapper.find("[data-testid='s23-card-link-3']").attributes("href")).toBe(
      "/conference/3",
    );
    expect(wrapper.find("[data-testid='s23-author-3']").attributes("href")).toBe(
      `/researchers/${encodeURIComponent("해시 요리사")}`,
    );
    expect(wrapper.find("[data-testid='s23-card-3']").text()).toContain("해시 테이블");
  });

  it("shows withdrawn authors without a profile link", async () => {
    api.getGallerySubmissions.mockResolvedValue({
      submissions: [makeItem(4, { author: null })],
      nextCursor: null,
    });
    const { wrapper } = await mountS23();
    expect(wrapper.find("[data-testid='s23-author-4']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s23-card-4']").text()).toContain("탈퇴한 연구원");
  });
});
