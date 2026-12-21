import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as loungeApi from "@/api/lounge";

import LoungeListView from "./LoungeListView.vue";
import {
  formatKstDateTime,
  SIMULATOR_SUMMARY_MAX_LENGTH,
  summarizeSimulatorState,
} from "./loungeFormat";
import {
  apiError,
  deferred,
  makeListItem,
  makeLoungeRouter,
  setupAuth,
  type AuthMode,
} from "./loungeTestUtils";

vi.mock("@/api/lounge", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/lounge")>();
  return { ...actual, listPosts: vi.fn() };
});

const listPosts = vi.mocked(loungeApi.listPosts);

async function mountS22(path = "/lounge", auth: AuthMode = "anon") {
  const pinia = await setupAuth(auth);
  const router = makeLoungeRouter({ list: LoungeListView });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(LoungeListView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

describe("S22 LoungeListView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listPosts.mockResolvedValue({ items: [makeListItem()], nextCursor: null });
  });

  it("글 카드에 카테고리·작성자 링크·KST 시각·수·채택·첨부 표시를 보여 준다", async () => {
    listPosts.mockResolvedValue({
      items: [
        makeListItem({ id: 1, is_answered: true, has_simulator_state: true }),
        makeListItem({ id: 2, category: "free", author: null, title: "자유 글" }),
      ],
      nextCursor: null,
    });
    const { wrapper } = await mountS22();

    expect(listPosts).toHaveBeenCalledWith({
      category: undefined,
      q: undefined,
      author: undefined,
    });
    const cards = wrapper.findAll("[data-testid='s22-post']");
    expect(cards).toHaveLength(2);
    expect(cards[0]!.find("[data-testid='post-category']").text()).toBe("질문");
    expect(cards[0]!.find("[data-testid='s22-answered']").exists()).toBe(true);
    expect(cards[0]!.find("[data-testid='s22-sim']").exists()).toBe(true);
    expect(cards[0]!.find("[data-testid='s22-author']").attributes("href")).toBe(
      `/researchers/${encodeURIComponent("작성자")}`,
    );
    expect(cards[0]!.find("[data-testid='s22-post-link']").attributes("href")).toBe(
      "/lounge/posts/1",
    );
    // 2026-12-21T03:00Z = KST 12:00
    expect(cards[0]!.text()).toContain("12:00");
    expect(cards[0]!.find("[data-testid='s22-counts']").text()).toContain("조회 10");
    expect(cards[1]!.find("[data-testid='s22-answered']").exists()).toBe(false);
    expect(cards[1]!.find("[data-testid='s22-author-gone']").exists()).toBe(true);
  });

  it("카테고리 탭을 누르면 URL 쿼리와 목록 요청이 함께 바뀐다", async () => {
    const { wrapper, router } = await mountS22();
    await wrapper.find("[data-testid='s22-tab-question']").trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.query).toEqual({ category: "question" });
    expect(listPosts).toHaveBeenLastCalledWith({
      category: "question",
      q: undefined,
      author: undefined,
    });
    expect(wrapper.find("[data-testid='s22-tab-question']").attributes("aria-pressed")).toBe(
      "true",
    );
    expect(wrapper.find("[data-testid='s22-tab-all']").attributes("aria-pressed")).toBe("false");
    // 필터 버튼이다: 탭 패턴(role="tab")을 흉내 내지 않는다
    expect(wrapper.find("[data-testid='s22-tab-question']").attributes("role")).toBeUndefined();

    await wrapper.find("[data-testid='s22-tab-all']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({});
  });

  it("검색어는 URL 쿼리(q)로 남고, 새로 열면 필터와 입력값이 복원된다", async () => {
    const { wrapper, router } = await mountS22("/lounge?category=free");
    await wrapper.find("[data-testid='s22-search-input']").setValue("  B+트리  ");
    await wrapper.find("[data-testid='s22-search']").trigger("submit");
    await flushPromises();

    expect(router.currentRoute.value.query).toEqual({ category: "free", q: "B+트리" });
    expect(listPosts).toHaveBeenLastCalledWith({
      category: "free",
      q: "B+트리",
      author: undefined,
    });

    listPosts.mockClear();
    const restored = await mountS22("/lounge?category=free&q=B%2B%ED%8A%B8%EB%A6%AC");
    expect(
      (restored.wrapper.find("[data-testid='s22-search-input']").element as HTMLInputElement).value,
    ).toBe("B+트리");
    expect(restored.wrapper.find("[data-testid='s22-tab-free']").attributes("aria-pressed")).toBe(
      "true",
    );
    expect(listPosts).toHaveBeenCalledWith({ category: "free", q: "B+트리", author: undefined });
  });

  it("잘못된 category 쿼리는 무시하고 전체를 보여 준다", async () => {
    await mountS22("/lounge?category=hack");
    expect(listPosts).toHaveBeenCalledWith({
      category: undefined,
      q: undefined,
      author: undefined,
    });
  });

  it("더 보기는 커서로 다음 쪽을 이어 붙이고, 마지막 쪽이면 버튼을 숨긴다", async () => {
    listPosts
      .mockResolvedValueOnce({ items: [makeListItem({ id: 3 })], nextCursor: "cur-1" })
      .mockResolvedValueOnce({
        items: [makeListItem({ id: 3 }), makeListItem({ id: 2, title: "둘째 쪽" })],
        nextCursor: null,
      });
    const { wrapper } = await mountS22("/lounge?category=question");

    await wrapper.find("[data-testid='s22-more']").trigger("click");
    await flushPromises();

    expect(listPosts).toHaveBeenLastCalledWith({
      category: "question",
      q: undefined,
      author: undefined,
      cursor: "cur-1",
    });
    // 중복 id는 한 번만
    expect(wrapper.findAll("[data-testid='s22-post']")).toHaveLength(2);
    expect(wrapper.text()).toContain("둘째 쪽");
    expect(wrapper.find("[data-testid='s22-more']").exists()).toBe(false);
  });

  it("더 보기 요청 중에 필터를 바꿔도 새 목록의 더 보기가 막히지 않는다", async () => {
    const stale = deferred<Awaited<ReturnType<typeof loungeApi.listPosts>>>();
    listPosts
      .mockResolvedValueOnce({ items: [makeListItem({ id: 30 })], nextCursor: "all-1" })
      .mockReturnValueOnce(stale.promise)
      .mockResolvedValueOnce({ items: [makeListItem({ id: 20 })], nextCursor: "question-1" })
      .mockResolvedValueOnce({ items: [makeListItem({ id: 30 })], nextCursor: "all-1" })
      .mockResolvedValueOnce({
        items: [makeListItem({ id: 29, title: "다음 쪽" })],
        nextCursor: null,
      });
    const { wrapper } = await mountS22();

    // 1) 전체에서 "더 보기"를 누르고 응답 전에 2) 질문 탭 3) 다시 전체
    await wrapper.find("[data-testid='s22-more']").trigger("click");
    expect(wrapper.find("[data-testid='s22-more']").text()).toBe("불러오는 중…");
    await wrapper.find("[data-testid='s22-tab-question']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s22-more']").attributes("disabled")).toBeUndefined();
    await wrapper.find("[data-testid='s22-tab-all']").trigger("click");
    await flushPromises();

    const more = wrapper.find("[data-testid='s22-more']");
    expect(more.attributes("disabled")).toBeUndefined();
    expect(more.text()).toBe("더 보기");

    // 늦게 온 옛 응답은 버리고, 새 목록의 더 보기는 실제로 요청한다
    stale.resolve({ items: [makeListItem({ id: 999, title: "옛 응답" })], nextCursor: null });
    await flushPromises();
    expect(wrapper.text()).not.toContain("옛 응답");
    await wrapper.find("[data-testid='s22-more']").trigger("click");
    await flushPromises();
    expect(listPosts).toHaveBeenLastCalledWith({
      category: undefined,
      q: undefined,
      author: undefined,
      cursor: "all-1",
    });
    expect(wrapper.text()).toContain("다음 쪽");
  });

  it("더 보기 실패는 이미 받은 목록을 지우지 않고 다시 시도할 수 있다", async () => {
    listPosts
      .mockResolvedValueOnce({ items: [makeListItem({ id: 3 })], nextCursor: "cur-1" })
      .mockRejectedValueOnce(apiError(500, "INTERNAL_ERROR"))
      .mockResolvedValueOnce({ items: [makeListItem({ id: 2 })], nextCursor: null });
    const { wrapper } = await mountS22();

    await wrapper.find("[data-testid='s22-more']").trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='s22-post']")).toHaveLength(1);
    expect(wrapper.find("[data-testid='s22-more-error']").exists()).toBe(true);

    await wrapper
      .find("[data-testid='s22-more-error'] [data-testid='error-retry']")
      .trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='s22-post']")).toHaveLength(2);
  });

  it("글이 없으면 빈 상태를, 필터가 있으면 필터용 문구를 보여 준다", async () => {
    listPosts.mockResolvedValue({ items: [], nextCursor: null });
    const { wrapper } = await mountS22();
    expect(wrapper.find("[data-testid='s22-empty']").text()).toContain("아직 라운지에 글이 없어요");

    const filtered = await mountS22("/lounge?q=zz");
    expect(filtered.wrapper.find("[data-testid='s22-empty']").text()).toContain(
      "조건에 맞는 글이 없어요",
    );
  });

  it("목록 요청이 실패하면 에러 상태와 다시 시도를 보여 준다", async () => {
    listPosts.mockRejectedValueOnce(apiError(503, "SERVICE_UNAVAILABLE"));
    const { wrapper } = await mountS22();
    expect(wrapper.find("[data-testid='s22-error']").exists()).toBe(true);

    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='s22-error']").exists()).toBe(false);
    expect(wrapper.findAll("[data-testid='s22-post']")).toHaveLength(1);
  });

  it("비로그인: 내 글 버튼이 없고 글쓰기는 로그인 뒤 /lounge/write로 돌아오게 한다", async () => {
    const { wrapper } = await mountS22("/lounge?mine=1");
    expect(wrapper.find("[data-testid='s22-mine']").exists()).toBe(false);
    // mine=1이어도 비로그인이면 author=me를 보내지 않는다(401 방지)
    expect(listPosts).toHaveBeenCalledWith({
      category: undefined,
      q: undefined,
      author: undefined,
    });
    expect(wrapper.find("[data-testid='s22-write']").attributes("href")).toBe(
      "/login?redirect=/lounge/write",
    );
    expect(wrapper.find("[data-testid='lounge-login-notice']").text()).toContain("내 글");
  });

  it("로그인: 내 글을 켜면 author=me로 요청하고 URL에 mine=1을 남긴다", async () => {
    const { wrapper, router } = await mountS22("/lounge", "user");
    expect(wrapper.find("[data-testid='s22-write']").attributes("href")).toBe("/lounge/write");

    await wrapper.find("[data-testid='s22-mine']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ mine: "1" });
    expect(listPosts).toHaveBeenLastCalledWith({ category: undefined, q: undefined, author: "me" });
    expect(wrapper.find("[data-testid='s22-mine']").attributes("aria-pressed")).toBe("true");
  });
});

describe("loungeFormat", () => {
  it("KST로 시각을 보여 주고 잘못된 값은 빈 문자열", () => {
    expect(formatKstDateTime("2026-12-21T15:30:00Z")).toContain("00:30");
    expect(formatKstDateTime("nope")).toBe("");
  });

  it("시뮬레이터 상태 요약은 형식이 어긋나도 예외 없이 처리한다", () => {
    expect(summarizeSimulatorState(null)).toBeNull();
    expect(summarizeSimulatorState({ config: {} })).toBeNull();
    expect(
      summarizeSimulatorState({
        type: "cpu_scheduler",
        config: { algorithm: "RR", quantum: 2 },
        t: 7,
        experiment_slug: "cpu-scheduling",
      }),
    ).toEqual({
      typeKey: "cpu_scheduler",
      typeLabel: "CPU 스케줄링",
      summary: "RR · 퀀텀 2 · t=7",
      experimentSlug: "cpu-scheduling",
    });
    const broken = summarizeSimulatorState({
      type: "cpu_scheduler",
      experiment_slug: "../evil",
    });
    expect(broken).toMatchObject({ summary: "", experimentSlug: null });
    expect(summarizeSimulatorState({ type: "cache_toggle", t: 1 })).toMatchObject({
      typeLabel: "캐시 토글",
      summary: "",
    });
  });

  it("API로 직접 만든 긴 상태 값은 요약과 타입 이름을 말줄임으로 자른다", () => {
    const long = summarizeSimulatorState({
      type: "cpu_scheduler",
      config: { algorithm: "A".repeat(200), quantum: 2 },
      t: 1,
    });
    expect(long!.summary.length).toBe(SIMULATOR_SUMMARY_MAX_LENGTH);
    expect(long!.summary.endsWith("…")).toBe(true);
    expect(long!.summary.startsWith("AAAA")).toBe(true);

    const unknownType = summarizeSimulatorState({ type: "x".repeat(200) });
    expect(unknownType!.typeLabel.length).toBeLessThanOrEqual(SIMULATOR_SUMMARY_MAX_LENGTH);
    expect(unknownType!.typeLabel.endsWith("…")).toBe(true);

    // 짧은 요약은 그대로
    expect(
      summarizeSimulatorState({ type: "cpu_scheduler", config: { algorithm: "FCFS" }, t: 0 })!
        .summary,
    ).toBe("FCFS · t=0");
  });
});
