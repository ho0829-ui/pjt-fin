import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as loungeApi from "@/api/lounge";
import * as recApi from "@/api/recommendations";

import {
  apiError,
  deferred,
  makeComment,
  makeLoungeRouter,
  makePost,
  setupAuth,
  type AuthMode,
} from "../S22-lounge/loungeTestUtils";
import PostDetailView from "./PostDetailView.vue";

vi.mock("@/api/lounge", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/lounge")>();
  return {
    ...actual,
    getPost: vi.fn(),
    listComments: vi.fn(),
    createComment: vi.fn(),
    updateComment: vi.fn(),
    deleteComment: vi.fn(),
    likePost: vi.fn(),
    unlikePost: vi.fn(),
    acceptComment: vi.fn(),
    clearAcceptedComment: vi.fn(),
    deletePost: vi.fn(),
  };
});

vi.mock("@/api/recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/recommendations")>();
  return { ...actual, getRecommendations: vi.fn(), recordRecommendationClick: vi.fn() };
});

const api = vi.mocked(loungeApi);

async function mountS26(path = "/lounge/posts/7", auth: AuthMode = "user", nickname = "작성자") {
  const pinia = await setupAuth(auth, nickname);
  const router = makeLoungeRouter({ detail: PostDetailView });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(PostDetailView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

describe("S26 PostDetailView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getPost.mockResolvedValue(makePost());
    api.listComments.mockResolvedValue({ items: [], nextCursor: null });
    vi.mocked(recApi.getRecommendations).mockResolvedValue([]);
  });

  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).__s26Pwned;
    vi.restoreAllMocks();
  });

  it("본문의 원문 HTML·위험 링크는 실행되지 않는다(<script>·이벤트 속성·javascript:·data: 링크)", async () => {
    api.getPost.mockResolvedValue(
      makePost({
        body: [
          "**굵게**",
          "",
          "<script>window.__s26Pwned = true</script>",
          '<img src="x" onerror="window.__s26Pwned = true">',
          '<a href="javascript:alert(1)">링크</a>',
          "",
          "[마크다운 링크](javascript:alert(1))",
          "",
          "[데이터 링크](data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==)",
        ].join("\n"),
      }),
    );
    const { wrapper } = await mountS26();
    await flushPromises();

    const view = wrapper.find("[data-testid='markdown-view']");
    expect(view.find("strong").text()).toBe("굵게");
    const root = view.element as HTMLElement;
    expect(root.querySelector("script")).toBeNull();
    expect(root.querySelector("img")).toBeNull();
    expect(root.querySelector("[onerror]")).toBeNull();
    for (const link of Array.from(root.querySelectorAll("a"))) {
      expect(link.getAttribute("href") ?? "").not.toMatch(/^\s*(javascript|data|vbscript):/i);
    }
    expect((window as unknown as Record<string, unknown>).__s26Pwned).toBeUndefined();
  });

  it("글 안에서 돌릴 수 없는 첨부는 요약과 '이 실험 열기'로 보여 준다", async () => {
    api.getPost.mockResolvedValue(
      makePost({
        simulator_state: { type: "hash_table", config: {}, step: 0, experiment_slug: "hash-table" },
      }),
    );
    const { wrapper } = await mountS26();
    expect(wrapper.find("[data-testid='sim-preview-type']").text()).toBe("해시 테이블");
    expect(wrapper.find("[data-testid='sim-preview-open']").attributes("href")).toBe(
      "/experiments/hash-table",
    );
  });

  it("CPU 실험 첨부는 글 안에서 바로 돌린다", async () => {
    api.getPost.mockResolvedValue(
      makePost({
        simulator_state: { type: "cpu_scheduler", config: { algorithm: "RR", quantum: 2 }, t: 7 },
      }),
    );
    const { wrapper } = await mountS26();
    expect(wrapper.find("[data-testid='shared-cpu']").text()).toContain("RR · 퀀텀 2");
    expect(wrapper.find("[data-testid='sim-preview']").exists()).toBe(false);
  });

  it("관련 실험 추천을 context=post로 부른다", async () => {
    await mountS26();
    expect(recApi.getRecommendations).toHaveBeenCalledWith(
      expect.objectContaining({ context: "post", post: 7 }),
    );
    expect(api.getPost).toHaveBeenCalledWith(7);
    expect(api.listComments).toHaveBeenCalledWith(7);
  });

  it("좋아요는 낙관적으로 올리고, 진행 중 중복 클릭은 무시하며, 서버 값으로 맞춘다", async () => {
    const pending = deferred<{ liked: boolean; like_count: number }>();
    api.likePost.mockReturnValue(pending.promise);
    const { wrapper } = await mountS26();

    const like = wrapper.find("[data-testid='s26-like']");
    await like.trigger("click");
    expect(wrapper.find("[data-testid='s26-like-count']").text()).toBe("4");
    expect(like.attributes("aria-pressed")).toBe("true");
    await like.trigger("click");
    expect(api.likePost).toHaveBeenCalledTimes(1);

    pending.resolve({ liked: true, like_count: 10 });
    await flushPromises();
    expect(wrapper.find("[data-testid='s26-like-count']").text()).toBe("10");
  });

  it("좋아요가 실패하면 되돌리고 안내한다", async () => {
    api.getPost.mockResolvedValue(makePost({ liked_by_me: true, like_count: 3 }));
    const pending = deferred<void>();
    api.unlikePost.mockReturnValue(pending.promise);
    const { wrapper } = await mountS26();

    await wrapper.find("[data-testid='s26-like']").trigger("click");
    expect(wrapper.find("[data-testid='s26-like-count']").text()).toBe("2");
    pending.reject(apiError(503, "SERVICE_UNAVAILABLE", "점검 중"));
    await flushPromises();
    expect(wrapper.find("[data-testid='s26-like-count']").text()).toBe("3");
    expect(wrapper.find("[data-testid='s26-like']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.find("[data-testid='s26-action-error']").text()).toContain("점검 중");
  });

  it("비로그인은 좋아요를 보내지 않고 로그인 안내를 보여 준다(댓글 입력 없음)", async () => {
    const { wrapper } = await mountS26("/lounge/posts/7", "anon");
    await wrapper.find("[data-testid='s26-like']").trigger("click");
    expect(api.likePost).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='s26-like-count']").text()).toBe("3");
    expect(wrapper.find("[data-testid='lounge-login-notice']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='lounge-login-link']").attributes("href")).toBe(
      "/login?redirect=/lounge/posts/7",
    );
    expect(wrapper.find("[data-testid='s26-comment-form']").exists()).toBe(false);
  });

  it("이메일 미인증은 좋아요·댓글 대신 인증 안내를 보여 준다", async () => {
    const { wrapper } = await mountS26("/lounge/posts/7", "unverified");
    await wrapper.find("[data-testid='s26-like']").trigger("click");
    expect(api.likePost).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='lounge-verify-notice']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s26-comment-form']").exists()).toBe(false);
  });

  it("댓글을 쓰고, 답글은 parent_id를 실어 부모 아래에 붙인다", async () => {
    const parent = makeComment({ id: 100, author: { nickname: "댓글러" } });
    api.listComments.mockResolvedValue({ items: [parent], nextCursor: null });
    api.getPost.mockResolvedValue(makePost({ comment_count: 1 }));
    api.createComment
      .mockResolvedValueOnce(
        makeComment({ id: 101, body: "새 댓글", author: { nickname: "작성자" } }),
      )
      .mockResolvedValueOnce(
        makeComment({
          id: 102,
          parent_id: 100,
          body: "답글입니다",
          author: { nickname: "작성자" },
        }),
      );
    const { wrapper } = await mountS26();

    await wrapper.find("[data-testid='s26-comment-input']").setValue("새 댓글");
    await wrapper.find("[data-testid='s26-comment-form']").trigger("submit");
    await flushPromises();
    expect(api.createComment).toHaveBeenNthCalledWith(1, 7, { body: "새 댓글" });
    expect(wrapper.find("[data-testid='s26-comment-count']").text()).toBe("2");
    expect(
      (wrapper.find("[data-testid='s26-comment-input']").element as HTMLTextAreaElement).value,
    ).toBe("");

    await wrapper
      .find("[data-testid='comment-100'] [data-testid='comment-reply']")
      .trigger("click");
    await wrapper.find("[data-testid='s26-reply-input']").setValue("답글입니다");
    await wrapper.find("[data-testid='s26-reply-form']").trigger("submit");
    await flushPromises();
    expect(api.createComment).toHaveBeenNthCalledWith(2, 7, { body: "답글입니다", parent_id: 100 });

    const bodies = wrapper.findAll("[data-testid='comment-body']").map((n) => n.text());
    // 답글은 부모 바로 아래, 새 최상위 댓글보다 앞
    expect(bodies).toEqual(["문맥 교환 때문이에요.", "답글입니다", "새 댓글"]);
    expect(wrapper.find("[data-testid='comment-102']").classes()).toContain("comment-reply");
    expect(wrapper.find("[data-testid='s26-reply-form']").exists()).toBe(false);
  });

  it("비로그인·미인증에게는 '답글' 버튼을 보이지 않는다(안내는 댓글 영역 아래)", async () => {
    api.listComments.mockResolvedValue({ items: [makeComment({ id: 100 })], nextCursor: null });

    const anon = await mountS26("/lounge/posts/7", "anon");
    expect(anon.wrapper.find("[data-testid='comment-100']").exists()).toBe(true);
    expect(anon.wrapper.find("[data-testid='comment-reply']").exists()).toBe(false);
    const anonComments = anon.wrapper.find("[data-testid='s26-comments']");
    expect(anonComments.find("[data-testid='lounge-login-notice']").exists()).toBe(true);

    const unverified = await mountS26("/lounge/posts/7", "unverified");
    expect(unverified.wrapper.find("[data-testid='comment-reply']").exists()).toBe(false);
    const unverifiedComments = unverified.wrapper.find("[data-testid='s26-comments']");
    expect(unverifiedComments.find("[data-testid='lounge-verify-notice']").exists()).toBe(true);
  });

  it("새 댓글을 단 뒤 '댓글 더 보기'로 받은 옛 댓글은 id 순서로 끼워 넣는다", async () => {
    api.getPost.mockResolvedValue(makePost({ comment_count: 4 }));
    api.listComments
      .mockResolvedValueOnce({
        items: [makeComment({ id: 100, body: "첫째" }), makeComment({ id: 101, body: "둘째" })],
        nextCursor: "c-101",
      })
      .mockResolvedValueOnce({
        items: [makeComment({ id: 102, body: "셋째" }), makeComment({ id: 103, body: "넷째" })],
        nextCursor: null,
      });
    api.createComment.mockResolvedValue(
      makeComment({ id: 300, body: "방금 쓴 댓글", author: { nickname: "작성자" } }),
    );
    const { wrapper } = await mountS26();

    await wrapper.find("[data-testid='s26-comment-input']").setValue("방금 쓴 댓글");
    await wrapper.find("[data-testid='s26-comment-form']").trigger("submit");
    await flushPromises();
    await wrapper.find("[data-testid='s26-comments-more']").trigger("click");
    await flushPromises();

    expect(api.listComments).toHaveBeenLastCalledWith(7, { cursor: "c-101" });
    const bodies = wrapper.findAll("[data-testid='comment-body']").map((n) => n.text());
    expect(bodies).toEqual(["첫째", "둘째", "셋째", "넷째", "방금 쓴 댓글"]);
  });

  it("'댓글 더 보기' 요청 중에 다른 글로 옮겨도 새 글의 '댓글 더 보기'가 막히지 않는다", async () => {
    const stale = deferred<Awaited<ReturnType<typeof loungeApi.listComments>>>();
    api.getPost.mockImplementation(async (id: number) => makePost({ id }));
    api.listComments
      .mockResolvedValueOnce({ items: [makeComment({ id: 100 })], nextCursor: "c-7" })
      .mockReturnValueOnce(stale.promise)
      .mockResolvedValueOnce({
        items: [makeComment({ id: 200, post_id: 8, body: "8번 글 댓글" })],
        nextCursor: "c-8",
      })
      .mockResolvedValueOnce({
        items: [makeComment({ id: 201, post_id: 8, body: "8번 글 다음 댓글" })],
        nextCursor: null,
      });
    const { wrapper, router } = await mountS26();

    await wrapper.find("[data-testid='s26-comments-more']").trigger("click");
    expect(wrapper.find("[data-testid='s26-comments-more']").text()).toBe("불러오는 중…");

    await router.push("/lounge/posts/8");
    await flushPromises();
    const more = wrapper.find("[data-testid='s26-comments-more']");
    expect(more.attributes("disabled")).toBeUndefined();
    expect(more.text()).toBe("댓글 더 보기");

    // 늦게 온 7번 글 응답은 버린다
    stale.resolve({ items: [makeComment({ id: 999, body: "7번 글 옛 응답" })], nextCursor: null });
    await flushPromises();
    expect(wrapper.text()).not.toContain("7번 글 옛 응답");

    await wrapper.find("[data-testid='s26-comments-more']").trigger("click");
    await flushPromises();
    expect(api.listComments).toHaveBeenLastCalledWith(8, { cursor: "c-8" });
    expect(wrapper.text()).toContain("8번 글 다음 댓글");
  });

  it("댓글 작성 429는 쓰기 제한 안내를 보여 준다", async () => {
    api.createComment.mockRejectedValue(
      apiError(429, "RATE_LIMITED", "많아요", { retryAfter: 30 }),
    );
    const { wrapper } = await mountS26();
    await wrapper.find("[data-testid='s26-comment-input']").setValue("또 댓글");
    await wrapper.find("[data-testid='s26-comment-form']").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-testid='s26-comment-error']").text()).toContain("30초");
  });

  it("삭제된 댓글은 서버 응답대로 '삭제된 댓글입니다'로 보인다", async () => {
    api.listComments.mockResolvedValue({
      items: [
        makeComment({ id: 100, is_deleted: true, body: "", author: null }),
        makeComment({ id: 101, parent_id: 100, body: "살아 있는 답글" }),
      ],
      nextCursor: null,
    });
    const { wrapper } = await mountS26();
    expect(wrapper.find("[data-testid='comment-100']").text()).toBe("삭제된 댓글입니다");
    expect(wrapper.find("[data-testid='comment-100'] [data-testid='comment-reply']").exists()).toBe(
      false,
    );
    expect(wrapper.find("[data-testid='comment-101']").text()).toContain("살아 있는 답글");
  });

  it("내 댓글 삭제: 답글이 있으면 자리만 남기고 수를 줄인다", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    api.getPost.mockResolvedValue(makePost({ comment_count: 2 }));
    api.listComments.mockResolvedValue({
      items: [
        makeComment({ id: 100, author: { nickname: "작성자" } }),
        makeComment({ id: 101, parent_id: 100, author: { nickname: "댓글러" }, body: "답글" }),
      ],
      nextCursor: null,
    });
    api.deleteComment.mockResolvedValue(undefined);
    const { wrapper } = await mountS26();

    await wrapper
      .find("[data-testid='comment-100'] [data-testid='comment-delete']")
      .trigger("click");
    await flushPromises();
    expect(api.deleteComment).toHaveBeenCalledWith(100);
    expect(wrapper.find("[data-testid='comment-100']").text()).toBe("삭제된 댓글입니다");
    expect(wrapper.find("[data-testid='s26-comment-count']").text()).toBe("1");
    // 남의 댓글에는 수정·삭제가 없다
    expect(
      wrapper.find("[data-testid='comment-101'] [data-testid='comment-delete']").exists(),
    ).toBe(false);
  });

  it("채택 버튼은 질문 글 작성자에게만, 남의 댓글에만 보인다", async () => {
    const items = [
      makeComment({ id: 100, author: { nickname: "댓글러" } }),
      makeComment({ id: 101, author: { nickname: "작성자" }, body: "내 댓글" }),
    ];
    api.listComments.mockResolvedValue({ items, nextCursor: null });

    api.getPost.mockResolvedValue(makePost({ category: "question", is_mine: true }));
    const mine = await mountS26();
    expect(
      mine.wrapper.find("[data-testid='comment-100'] [data-testid='comment-accept']").exists(),
    ).toBe(true);
    expect(
      mine.wrapper.find("[data-testid='comment-101'] [data-testid='comment-accept']").exists(),
    ).toBe(false);

    api.getPost.mockResolvedValue(makePost({ category: "free", is_mine: true }));
    const freePost = await mountS26();
    expect(freePost.wrapper.find("[data-testid='comment-accept']").exists()).toBe(false);

    api.getPost.mockResolvedValue(makePost({ category: "question", is_mine: false }));
    const notMine = await mountS26("/lounge/posts/7", "user", "댓글러");
    expect(notMine.wrapper.find("[data-testid='comment-accept']").exists()).toBe(false);
  });

  it("채택하면 채택된 댓글을 강조하고, 채택 취소로 되돌린다", async () => {
    api.listComments.mockResolvedValue({
      items: [makeComment({ id: 100, author: { nickname: "댓글러" } })],
      nextCursor: null,
    });
    api.getPost.mockResolvedValue(makePost({ category: "question", is_mine: true }));
    api.acceptComment.mockResolvedValue(
      makePost({ category: "question", is_mine: true, accepted_comment_id: 100 }),
    );
    api.clearAcceptedComment.mockResolvedValue(undefined);
    const { wrapper } = await mountS26();

    await wrapper.find("[data-testid='comment-accept']").trigger("click");
    await flushPromises();
    expect(api.acceptComment).toHaveBeenCalledWith(7, 100);
    expect(wrapper.find("[data-testid='comment-100']").classes()).toContain("comment-accepted");
    expect(wrapper.find("[data-testid='comment-accepted-badge']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s26-answered']").exists()).toBe(true);

    await wrapper.find("[data-testid='comment-unaccept']").trigger("click");
    await flushPromises();
    expect(api.clearAcceptedComment).toHaveBeenCalledWith(7);
    expect(wrapper.find("[data-testid='comment-accepted-badge']").exists()).toBe(false);
  });

  it("본인 글은 수정·삭제를 보이고, 학회 토론 글은 삭제를 숨긴다", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    api.getPost.mockResolvedValue(makePost({ is_mine: true, category: "free" }));
    api.deletePost.mockResolvedValue(undefined);
    const { wrapper, router } = await mountS26();
    expect(wrapper.find("[data-testid='s26-edit']").attributes("href")).toBe(
      "/lounge/posts/7/edit",
    );

    await wrapper.find("[data-testid='s26-delete']").trigger("click");
    await flushPromises();
    expect(api.deletePost).toHaveBeenCalledWith(7);
    expect(router.currentRoute.value.path).toBe("/lounge");

    api.getPost.mockResolvedValue(makePost({ is_mine: true, category: "conference" }));
    const conference = await mountS26();
    expect(conference.wrapper.find("[data-testid='s26-edit']").exists()).toBe(true);
    expect(conference.wrapper.find("[data-testid='s26-delete']").exists()).toBe(false);

    api.getPost.mockResolvedValue(makePost({ is_mine: false }));
    const other = await mountS26();
    expect(other.wrapper.find("[data-testid='s26-edit']").exists()).toBe(false);
  });

  it("글 삭제 확인을 취소하면 요청하지 않는다", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    api.getPost.mockResolvedValue(makePost({ is_mine: true }));
    const { wrapper } = await mountS26();
    await wrapper.find("[data-testid='s26-delete']").trigger("click");
    expect(api.deletePost).not.toHaveBeenCalled();
  });

  it("없는 글(404)과 잘못된 id는 '글을 찾을 수 없어요'를 보여 준다", async () => {
    api.getPost.mockRejectedValue(apiError(404, "NOT_FOUND", "게시글을 찾을 수 없어요."));
    const { wrapper } = await mountS26();
    expect(wrapper.find("[data-testid='s26-not-found']").exists()).toBe(true);
    expect(api.listComments).not.toHaveBeenCalled();

    api.getPost.mockClear();
    const bad = await mountS26("/lounge/posts/abc");
    expect(bad.wrapper.find("[data-testid='s26-not-found']").exists()).toBe(true);
    expect(api.getPost).not.toHaveBeenCalled();
  });

  it("그 밖의 오류는 에러 상태와 다시 시도를 보여 준다", async () => {
    api.getPost.mockRejectedValueOnce(apiError(500, "INTERNAL_ERROR"));
    const { wrapper } = await mountS26();
    expect(wrapper.find("[data-testid='s26-error']").exists()).toBe(true);
    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s26-post']").exists()).toBe(true);
  });
});
