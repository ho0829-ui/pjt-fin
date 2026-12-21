import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as conferenceApi from "@/api/conference";
import { ApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";

import ResearcherProfileView from "./ResearcherProfileView.vue";

vi.mock("@/api/conference", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/conference")>();
  return {
    ...actual,
    getResearcherProfile: vi.fn(),
    followResearcher: vi.fn(),
    unfollowResearcher: vi.fn(),
    getPostsByAuthor: vi.fn(),
  };
});

const api = vi.mocked(conferenceApi);

function makeProfile(
  overrides: Partial<conferenceApi.ResearcherProfile> = {},
): conferenceApi.ResearcherProfile {
  return {
    nickname: "커널탐험가",
    joined_at: "2026-12-14T00:00:00Z",
    progress: { completed: 3, total: 12 },
    accepted_submissions: [],
    followers_count: 4,
    following_count: 2,
    is_following: false,
    is_me: false,
    ...overrides,
  };
}

function makeSubmission(id: number): conferenceApi.SubmissionGalleryItem {
  return {
    id,
    title: `제출물 ${id}`,
    abstract: "요약",
    type_key: "db_index",
    author: { nickname: "커널탐험가" },
    like_count: 2,
    liked_by_me: false,
    created_at: "2026-12-20T00:00:00Z",
  };
}

function makePost(id: number): conferenceApi.LoungePostListItem {
  return {
    id,
    category: "question",
    title: `글 ${id}`,
    excerpt: "본문",
    author: { nickname: "커널탐험가" },
    like_count: 0,
    comment_count: 2,
    view_count: 10,
    has_simulator_state: false,
    is_answered: false,
    created_at: "2026-12-20T00:00:00Z",
  } as conferenceApi.LoungePostListItem;
}

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

async function mountS30(nickname = "커널탐험가", options: { authenticated?: boolean } = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  if (options.authenticated) {
    useAuthStore().setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "s30@example.com",
        nickname: "프로필테스터",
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
      { path: "/researchers/:nickname", name: "S30", component: ResearcherProfileView },
      { path: "/conference/:id", name: "S28", component: stub },
      { path: "/lounge", name: "S24", component: stub },
      { path: "/lounge/posts/:id", name: "S26", component: stub },
      { path: "/my-lab", name: "S20", component: stub },
      { path: "/login", name: "S02", component: stub },
    ],
  });
  await router.push(`/researchers/${encodeURIComponent(nickname)}`);
  await router.isReady();
  const wrapper = mount(ResearcherProfileView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

describe("S30 ResearcherProfileView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getResearcherProfile.mockResolvedValue(makeProfile());
    api.getPostsByAuthor.mockResolvedValue([]);
  });

  it("shows the header with counts, join date and progress", async () => {
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-nickname']").text()).toBe("커널탐험가");
    expect(wrapper.text()).toContain("2026.12.14 합류");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("4");
    expect(wrapper.find("[data-testid='s30-following']").text()).toBe("2");
    expect(wrapper.find("[data-testid='s30-progress']").text()).toContain("완료 3 / 전체 12");
    expect(wrapper.find("[role='progressbar']").attributes("aria-valuenow")).toBe("25");
  });

  it("shows not found with a link to the lounge on 404", async () => {
    api.getResearcherProfile.mockRejectedValueOnce(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "x" }),
    );
    const { wrapper } = await mountS30("없는사람");
    expect(wrapper.find("[data-testid='s30-not-found']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s30-back-lounge']").attributes("href")).toBe("/lounge");
  });

  it("shows an error and retries", async () => {
    api.getResearcherProfile
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }))
      .mockResolvedValueOnce(makeProfile());
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-error']").exists()).toBe(true);
    await wrapper.find("[data-testid='s30-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s30-nickname']").exists()).toBe(true);
  });

  it("shows 'my lab' instead of follow on my own profile", async () => {
    api.getResearcherProfile.mockResolvedValue(makeProfile({ is_me: true, is_following: null }));
    const { wrapper } = await mountS30("커널탐험가", { authenticated: true });
    expect(wrapper.find("[data-testid='s30-follow']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s30-my-lab']").attributes("href")).toBe("/my-lab");
  });

  it("asks anonymous users to log in instead of following", async () => {
    api.getResearcherProfile.mockResolvedValue(makeProfile({ is_following: null }));
    const { wrapper, router } = await mountS30();
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    expect(api.followResearcher).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='s30-notice']").text()).toContain("로그인하면");
    const href = wrapper.find("[data-testid='s30-login-link']").attributes("href") ?? "";
    const target = router.resolve(href);
    expect(target.path).toBe("/login");
    // 로그인 후 이 프로필로 돌아온다
    expect(target.query.redirect).toBe(router.currentRoute.value.fullPath);
  });

  it("follows optimistically, ignores repeat clicks and applies the server count", async () => {
    const pending = deferred<conferenceApi.FollowResult>();
    api.followResearcher.mockReturnValueOnce(pending.promise);
    const { wrapper } = await mountS30("커널탐험가", { authenticated: true });

    const btn = () => wrapper.find("[data-testid='s30-follow']");
    await btn().trigger("click");
    expect(btn().text()).toBe("팔로잉");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("5");

    await btn().trigger("click");
    expect(api.followResearcher).toHaveBeenCalledTimes(1);
    expect(api.unfollowResearcher).not.toHaveBeenCalled();

    pending.resolve({ following: true, followers_count: 8 });
    await flushPromises();
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("8");
  });

  it("rolls back an unfollow that fails", async () => {
    api.getResearcherProfile.mockResolvedValue(
      makeProfile({ is_following: true, followers_count: 6 }),
    );
    api.unfollowResearcher.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }),
    );
    const { wrapper } = await mountS30("커널탐험가", { authenticated: true });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    await flushPromises();
    expect(api.unfollowResearcher).toHaveBeenCalledWith("커널탐험가");
    expect(wrapper.find("[data-testid='s30-follow']").text()).toBe("팔로잉");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("6");
    expect(wrapper.find("[data-testid='s30-notice']").text()).toContain("반영하지 못했어요");
  });

  it("keeps the new profile when navigating away while a follow request is pending", async () => {
    const pending = deferred<conferenceApi.FollowResult>();
    api.followResearcher.mockReturnValueOnce(pending.promise);
    api.getResearcherProfile.mockImplementation(async (name: string) =>
      name === "커널탐험가"
        ? makeProfile()
        : makeProfile({ nickname: name, followers_count: 2, following_count: 1 }),
    );
    const { wrapper, router } = await mountS30("커널탐험가", { authenticated: true });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("5");

    await router.push(`/researchers/${encodeURIComponent("해시탐험가")}`);
    await flushPromises();
    pending.resolve({ following: true, followers_count: 5 });
    await flushPromises();

    expect(wrapper.find("[data-testid='s30-nickname']").text()).toBe("해시탐험가");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("2");
    expect(wrapper.find("[data-testid='s30-follow']").text()).toBe("팔로우");
    expect(wrapper.find("[data-testid='s30-follow']").attributes("aria-busy")).toBe("false");

    api.followResearcher.mockResolvedValueOnce({ following: true, followers_count: 3 });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    await flushPromises();
    expect(api.followResearcher).toHaveBeenLastCalledWith("해시탐험가");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("3");
  });

  it("does not roll back the new profile when the old follow request fails after navigating", async () => {
    let rejectFollow!: (e: unknown) => void;
    api.followResearcher.mockReturnValueOnce(
      new Promise((_, reject) => {
        rejectFollow = reject;
      }),
    );
    api.getResearcherProfile.mockImplementation(async (name: string) =>
      name === "커널탐험가" ? makeProfile() : makeProfile({ nickname: name, followers_count: 2 }),
    );
    const { wrapper, router } = await mountS30("커널탐험가", { authenticated: true });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    await router.push(`/researchers/${encodeURIComponent("해시탐험가")}`);
    await flushPromises();
    rejectFollow(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }));
    await flushPromises();
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("2");
    expect(wrapper.find("[data-testid='s30-notice']").exists()).toBe(false);
  });

  it("rolls back a follow that fails", async () => {
    api.followResearcher.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }),
    );
    const { wrapper } = await mountS30("커널탐험가", { authenticated: true });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s30-follow']").text()).toBe("팔로우");
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("4");
    expect(wrapper.find("[data-testid='s30-notice']").text()).toContain("반영하지 못했어요");
  });

  it("asks to log in again when following returns 401", async () => {
    api.followResearcher.mockRejectedValueOnce(
      new ApiError({ status: 401, code: "AUTH_REQUIRED", message: "x" }),
    );
    const { wrapper } = await mountS30("커널탐험가", { authenticated: true });
    await wrapper.find("[data-testid='s30-follow']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s30-followers']").text()).toBe("4");
    expect(wrapper.find("[data-testid='s30-notice']").text()).toContain("다시 로그인");
    expect(wrapper.find("[data-testid='s30-login-link']").exists()).toBe(true);
  });

  it("shows the join date in KST", async () => {
    api.getResearcherProfile.mockResolvedValue(makeProfile({ joined_at: "2026-12-13T16:30:00Z" }));
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-header']").text()).toContain("2026.12.14 합류");
  });

  it("lists up to 6 accepted submissions linking to the detail page", async () => {
    api.getResearcherProfile.mockResolvedValue(
      makeProfile({ accepted_submissions: [1, 2, 3, 4, 5, 6, 7].map(makeSubmission) }),
    );
    const { wrapper } = await mountS30();
    expect(wrapper.findAll("[data-testid^='s30-submission-']")).toHaveLength(6);
    expect(wrapper.find("[data-testid='s30-submission-1']").attributes("href")).toBe(
      "/conference/1",
    );
    expect(wrapper.find("[data-testid='s30-submission-1']").text()).toContain("인덱스");
  });

  it("shows the empty state when there are no accepted submissions", async () => {
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-submissions-empty']").text()).toContain(
      "아직 채택된 실험이 없어요",
    );
  });

  it("lists recent lounge posts by the author", async () => {
    api.getPostsByAuthor.mockResolvedValue([makePost(11), makePost(12)]);
    const { wrapper } = await mountS30();
    expect(api.getPostsByAuthor).toHaveBeenCalledWith("커널탐험가", 5);
    expect(wrapper.find("[data-testid='s30-post-11']").attributes("href")).toBe("/lounge/posts/11");
    expect(wrapper.find("[data-testid='s30-post-11']").text()).toContain("질문");
  });

  it("shows empty and 'coming soon' states for lounge posts", async () => {
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-posts-empty']").exists()).toBe(true);

    api.getPostsByAuthor.mockRejectedValueOnce(
      new ApiError({ status: 501, code: "SERVICE_UNAVAILABLE", message: "x" }),
    );
    const second = await mountS30();
    expect(second.wrapper.find("[data-testid='s30-posts-unavailable']").exists()).toBe(true);
  });

  it("shows an error state for lounge posts on other failures", async () => {
    api.getPostsByAuthor.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "x" }),
    );
    const { wrapper } = await mountS30();
    expect(wrapper.find("[data-testid='s30-posts-error']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s30-header']").exists()).toBe(true);
  });

  it("requests Korean and special-character nicknames as-is (encoded by the API layer)", async () => {
    await mountS30("연구원 #1/a");
    expect(api.getResearcherProfile).toHaveBeenCalledWith("연구원 #1/a");
  });
});

describe("conference API nickname encoding", () => {
  it("encodes the nickname in the request path", async () => {
    const actual = await vi.importActual<typeof import("@/api/conference")>("@/api/conference");
    const { apiClient } = await import("@/api/client");
    const spy = vi
      .spyOn(apiClient, "get")
      .mockResolvedValue({ status: 200, data: { data: makeProfile(), meta: {} } } as never);
    await actual.getResearcherProfile("연구원 #1/a");
    expect(spy).toHaveBeenCalledWith(`/researchers/${encodeURIComponent("연구원 #1/a")}`);
    spy.mockRestore();
  });
});

describe("conference API getPostsByAuthor", () => {
  it("reads {posts} from the lounge list and keeps at most `limit` items", async () => {
    const actual = await vi.importActual<typeof import("@/api/conference")>("@/api/conference");
    const { apiClient } = await import("@/api/client");
    const spy = vi.spyOn(apiClient, "get").mockResolvedValue({
      status: 200,
      data: {
        data: { posts: [makePost(1), makePost(2), makePost(3)] },
        meta: { next_cursor: null },
      },
    } as never);
    const posts = await actual.getPostsByAuthor("커널탐험가", 2);
    expect(spy).toHaveBeenCalledWith("/posts", { params: { author: "커널탐험가", limit: 2 } });
    expect(posts.map((p) => p.id)).toEqual([1, 2]);
    spy.mockRestore();
  });
});
