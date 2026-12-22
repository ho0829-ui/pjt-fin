import { enableAutoUnmount, flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as conceptsApi from "@/api/concepts";
import * as libraryApi from "@/api/library";
import type { LibraryDoc } from "@/api/library";

import LibraryDocView from "./LibraryDocView.vue";
import { apiError, makeDoc, mountAt } from "./libraryTestUtils";

vi.mock("@/api/library");
vi.mock("@/api/concepts");

const getLibraryDoc = vi.mocked(libraryApi.getLibraryDoc);
const getConceptVideos = vi.mocked(conceptsApi.getConceptVideos);
const scrolledTo = vi.fn<(heading: string) => void>();

enableAutoUnmount(afterEach);

beforeEach(() => {
  vi.resetAllMocks();
  getLibraryDoc.mockResolvedValue(makeDoc());
  getConceptVideos.mockResolvedValue([]);
  // jsdom에는 scrollIntoView가 없다
  Element.prototype.scrollIntoView = function (this: Element) {
    scrolledTo(this.textContent ?? "");
  };
});

describe("S21 문서", () => {
  it("본문·출처·관련 개념과 실험 링크를 보여 준다", async () => {
    getLibraryDoc.mockResolvedValue(
      makeDoc({
        sources: [
          { title: "위키", url: "https://example.com/a", license: "CC BY-SA 4.0" },
          { title: "옛 주소", url: "http://example.com/b", license: null },
        ],
      }),
    );
    const { wrapper } = await mountAt(LibraryDocView, "/library/docs/paging");
    expect(getLibraryDoc).toHaveBeenCalledExactlyOnceWith("paging");
    expect(wrapper.get("h1").text()).toBe("가상 메모리와 페이지 교체");
    expect(wrapper.get("[data-testid='markdown-view'] h2").text()).toBe("개념 소개");
    expect(wrapper.get("[data-testid='s21-try']").attributes("href")).toBe("/experiments/paging");

    const sources = wrapper.get("[data-testid='s21-doc-sources']");
    const links = sources.findAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]!.attributes("rel")).toBe("noopener noreferrer");
    expect(sources.text()).toContain("CC BY-SA 4.0");
    expect(sources.text()).toContain("옛 주소");

    const concept = wrapper.get("[data-testid='s21-doc-concepts'] a");
    expect(decodeURIComponent(concept.attributes("href")!)).toMatch(
      /^\/library\?q=페이지[+ ]폴트$/,
    );
  });

  it("목차를 누르면 그 절로 옮기고 주소는 바꾸지 않는다", async () => {
    const { wrapper, router } = await mountAt(LibraryDocView, "/library/docs/paging");
    const items = wrapper.findAll("[data-testid='s21-toc'] button");
    expect(items.map((item) => item.text())).toEqual(["개념 소개", "LRU 교체", "실험 방법"]);
    expect(scrolledTo).not.toHaveBeenCalled();
    await items[2]!.trigger("click");
    expect(scrolledTo).toHaveBeenCalledExactlyOnceWith("실험 방법");
    expect(document.activeElement?.textContent).toBe("실험 방법");
    expect(router.currentRoute.value.fullPath).toBe("/library/docs/paging");
  });

  it("절이 하나면 목차를 두지 않는다", async () => {
    getLibraryDoc.mockResolvedValue(makeDoc({ content: "## 하나\n본문" }));
    const { wrapper } = await mountAt(LibraryDocView, "/library/docs/paging");
    expect(wrapper.find("[data-testid='s21-toc']").exists()).toBe(false);
  });

  it("검색 결과의 절 제목으로 오면 그 절로 옮긴다", async () => {
    await mountAt(LibraryDocView, `/library/docs/paging#${encodeURIComponent("LRU 교체")}`);
    expect(scrolledTo).toHaveBeenCalledExactlyOnceWith("LRU 교체");
  });

  it.each([
    ["없는 제목", "없는 절"],
    ["겹치는 제목", "반복"],
  ])("%s이면 맨 위에 둔다", async (_name, hash) => {
    getLibraryDoc.mockResolvedValue(makeDoc({ content: "## 반복\n가\n\n## 반복\n나" }));
    await mountAt(LibraryDocView, `/library/docs/paging#${encodeURIComponent(hash)}`);
    expect(scrolledTo).not.toHaveBeenCalled();
  });

  it("검색에서 왔으면 그 결과로 돌아가는 링크를 둔다", async () => {
    const fromSearch = await mountAt(LibraryDocView, "/library/docs/paging", {
      back: "/library?q=page&building=os",
    });
    const back = fromSearch.wrapper.get("[data-testid='s21-back']");
    expect(back.attributes("href")).toBe("/library?q=page&building=os");
    expect(back.text()).toContain("검색 결과");
    fromSearch.wrapper.unmount();

    const direct = await mountAt(LibraryDocView, "/library/docs/paging", { back: "/campus" });
    expect(direct.wrapper.get("[data-testid='s21-back']").attributes("href")).toBe("/library");
  });

  it("영상이 있는 문서만 영상 목록을 두고, 재생 화면은 누른 뒤에 불러온다", async () => {
    const without = await mountAt(LibraryDocView, "/library/docs/paging");
    expect(getConceptVideos).not.toHaveBeenCalled();
    without.wrapper.unmount();

    const video = { youtube_id: "abcdefghijk", title: "강의", channel: "채널", published_at: null };
    getLibraryDoc.mockResolvedValue(makeDoc({ videos: [video] }));
    getConceptVideos.mockResolvedValue([video]);
    const { wrapper } = await mountAt(LibraryDocView, "/library/docs/paging");
    expect(wrapper.find("iframe").exists()).toBe(false);
    await wrapper.get("[data-testid='video-play-abcdefghijk']").trigger("click");
    expect(wrapper.find("iframe").exists()).toBe(true);
  });

  it("없는 문서는 도서관으로 안내한다", async () => {
    getLibraryDoc.mockRejectedValue(apiError(404, "NOT_FOUND"));
    const { wrapper } = await mountAt(LibraryDocView, "/library/docs/nope");
    expect(wrapper.get("[data-testid='s21-doc-not-found']").text()).toContain(
      "문서를 찾을 수 없어요",
    );
    expect(wrapper.get("[data-testid='s21-go-library']").attributes("href")).toBe("/library");
    expect(wrapper.find("[data-testid='s21-try']").exists()).toBe(false);
  });

  it("연결에 실패하면 다시 시도할 수 있다", async () => {
    getLibraryDoc.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR"));
    const { wrapper } = await mountAt(LibraryDocView, "/library/docs/paging");
    expect(wrapper.find("[data-testid='s21-doc-error']").exists()).toBe(true);
    await wrapper.get("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("가상 메모리와 페이지 교체");
  });

  it("다른 문서로 옮기면 늦게 온 이전 문서를 버린다", async () => {
    let resolveFirst: (value: LibraryDoc) => void = () => {};
    getLibraryDoc.mockReturnValueOnce(new Promise((resolve) => (resolveFirst = resolve)));
    const { wrapper, router } = await mountAt(LibraryDocView, "/library/docs/first");
    getLibraryDoc.mockResolvedValueOnce(makeDoc({ slug: "second", title: "둘째 문서" }));
    await router.push("/library/docs/second");
    await flushPromises();
    resolveFirst(makeDoc({ slug: "first", title: "첫 문서" }));
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("둘째 문서");
  });
});
