import { enableAutoUnmount, flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as conceptsApi from "@/api/concepts";
import * as libraryApi from "@/api/library";
import type { LibrarySearchResponse, LibrarySearchResult } from "@/api/library";

import { forgetLibrary } from "./libraryMemory";
import { cleanQuery, httpsUrl } from "./libraryQuery";
import { INDEX, apiError, conceptResult, docResult, mountAt } from "./libraryTestUtils";
import LibraryView from "./LibraryView.vue";

vi.mock("@/api/library");
vi.mock("@/api/concepts");

const searchLibrary = vi.mocked(libraryApi.searchLibrary);
const getLibraryIndex = vi.mocked(libraryApi.getLibraryIndex);
const getConceptVideos = vi.mocked(conceptsApi.getConceptVideos);

function found(results: LibrarySearchResult[], query = "deadlock"): LibrarySearchResponse {
  return { query, mode: "keyword", results };
}

function get(wrapper: VueWrapper, id: string) {
  return wrapper.get(`[data-testid='${id}']`);
}

function has(wrapper: VueWrapper, id: string): boolean {
  return wrapper.find(`[data-testid='${id}']`).exists();
}

async function submit(wrapper: VueWrapper, text: string): Promise<void> {
  await get(wrapper, "s21-search-input").setValue(text);
  await get(wrapper, "s21-search").trigger("submit");
  await flushPromises();
}

enableAutoUnmount(afterEach);

beforeEach(() => {
  vi.resetAllMocks();
  forgetLibrary();
  getLibraryIndex.mockResolvedValue(INDEX);
  searchLibrary.mockResolvedValue(found([docResult(), conceptResult()]));
});

describe("S21 검색 전", () => {
  it("건물별 문서 목록을 보여 주고 검색은 부르지 않는다", async () => {
    const { wrapper } = await mountAt(LibraryView, "/library");
    const labs = wrapper.findAll("[data-testid='s21-lab']");
    expect(labs.map((lab) => lab.get("h2").text())).toEqual(["운영체제 연구동", "네트워크 연구동"]);
    const link = labs[0]!.get("[data-testid='s21-doc-link']");
    expect(link.text()).toBe("CPU 스케줄링 실험실");
    expect(link.attributes("href")).toBe("/library/docs/cpu-scheduling");
    expect(searchLibrary).not.toHaveBeenCalled();
  });

  it("연구동을 고르면 그 건물의 문서만 남고 주소에 남는다", async () => {
    const { wrapper, router } = await mountAt(LibraryView, "/library");
    await get(wrapper, "s21-building-network").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ building: "network" });
    expect(wrapper.findAll("[data-testid='s21-lab']")).toHaveLength(1);
    expect(get(wrapper, "s21-building-network").attributes("aria-pressed")).toBe("true");
    expect(searchLibrary).not.toHaveBeenCalled();
  });

  it("목록을 못 불러오면 다시 시도할 수 있다", async () => {
    getLibraryIndex.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR"));
    const { wrapper } = await mountAt(LibraryView, "/library");
    expect(get(wrapper, "s21-index-error").text()).toContain("서버에 연결하지 못했어요");
    await get(wrapper, "error-retry").trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='s21-lab']")).toHaveLength(2);
  });

  it("문서가 하나도 없으면 비어 있다고 말한다", async () => {
    getLibraryIndex.mockResolvedValue([]);
    const { wrapper } = await mountAt(LibraryView, "/library");
    expect(get(wrapper, "s21-index-empty").text()).toContain("아직 읽을 문서가 없어요");
  });
});

describe("S21 검색", () => {
  it("글자를 칠 때는 부르지 않고 보낼 때만 주소에 남기며 찾는다", async () => {
    const { wrapper, router } = await mountAt(LibraryView, "/library?building=os");
    await get(wrapper, "s21-search-input").setValue("  round \n robin ");
    await flushPromises();
    expect(searchLibrary).not.toHaveBeenCalled();

    await get(wrapper, "s21-search").trigger("submit");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ q: "round robin", building: "os" });
    expect(searchLibrary).toHaveBeenCalledExactlyOnceWith("round robin", "os");
  });

  it("주소로 열면 검색어와 연구동이 살아난다", async () => {
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock&building=os");
    expect((get(wrapper, "s21-search-input").element as HTMLInputElement).value).toBe("deadlock");
    expect(get(wrapper, "s21-building-os").attributes("aria-pressed")).toBe("true");
    expect(searchLibrary).toHaveBeenCalledExactlyOnceWith("deadlock", "os");
  });

  it("문서 결과는 그 절로 가는 링크이고 글자로만 그린다", async () => {
    searchLibrary.mockResolvedValue(
      found([
        docResult({ title: "<b>제목</b>", snippet: "<img src=x onerror=alert(1)>" }),
        docResult({ title: "앞 글", heading: "앞 글", doc_slug: "intro" }),
      ]),
    );
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    const [row, intro] = wrapper.findAll("[data-testid='s21-result-doc']");
    expect(row!.find("img").exists()).toBe(false);
    expect(row!.get("[data-testid='s21-snippet']").text()).toBe("<img src=x onerror=alert(1)>");
    const link = row!.get("[data-testid='s21-doc-link']");
    expect(link.text()).toBe("<b>제목</b>");
    expect(decodeURIComponent(link.attributes("href")!)).toBe(
      "/library/docs/synchronization-and-deadlock#교착 상태의 발생과 해결",
    );
    expect(row!.text()).toContain("운영체제 연구동");
    expect(intro!.find("[data-testid='s21-heading']").exists()).toBe(false);
    expect(intro!.get("[data-testid='s21-doc-link']").attributes("href")).toBe(
      "/library/docs/intro",
    );
  });

  it("개념 결과는 출처 링크와 라이선스를 보이고, https가 아니면 링크로 만들지 않는다", async () => {
    searchLibrary.mockResolvedValue(
      found([conceptResult(), conceptResult({ source_url: "javascript:alert(1)" })]),
    );
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    const [safe, unsafe] = wrapper.findAll("[data-testid='s21-attribution']");
    expect(safe!.text()).toContain("위키백과");
    expect(safe!.text()).toContain("CC BY-SA 4.0");
    const link = safe!.get("a");
    expect(link.attributes("href")).toBe("https://ko.wikipedia.org/wiki/%EA%B5%90%EC%B0%A9");
    expect(link.attributes("target")).toBe("_blank");
    expect(link.attributes("rel")).toBe("noopener noreferrer");
    expect(unsafe!.find("a").exists()).toBe(false);
    expect(unsafe!.text()).toContain("CC BY-SA 4.0");
    // 공개 문서가 없는 연구동의 개념도 이름이 보인다
    expect(wrapper.get("[data-testid='s21-result-concept']").text()).toContain(
      "데이터베이스 연구동",
    );
  });

  it("키워드 검색이어도 오류처럼 보이지 않는다", async () => {
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    expect(has(wrapper, "error-state")).toBe(false);
    expect(get(wrapper, "s21-count").text()).toBe("‘deadlock’ 검색 결과 2개");
    expect(wrapper.text()).not.toMatch(/keyword|키워드|목업/);
  });

  it("결과가 없으면 전체에서 다시 찾을 수 있다", async () => {
    searchLibrary.mockResolvedValueOnce(found([]));
    const { wrapper, router } = await mountAt(LibraryView, "/library?q=deadlock&building=os");
    expect(get(wrapper, "s21-no-results").text()).toContain("맞는 결과가 없어요");
    await get(wrapper, "s21-search-everywhere").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ q: "deadlock" });
    expect(searchLibrary).toHaveBeenLastCalledWith("deadlock", null);
    expect(has(wrapper, "s21-results")).toBe(true);
  });

  it.each([
    [apiError(429, "RATE_LIMITED", 42), "검색을 너무 자주 했어요", "42초 후", true],
    [apiError(400, "VALIDATION_FAILED"), "검색어를 확인해 주세요", "", false],
    [apiError(0, "NETWORK_ERROR"), "검색하지 못했어요", "서버에 연결하지 못했어요", true],
  ])("오류를 나눠 안내한다 (%#)", async (error, title, detail, canRetry) => {
    searchLibrary.mockRejectedValueOnce(error);
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    expect(get(wrapper, "s21-search-error").text()).toContain(title);
    expect(get(wrapper, "s21-search-error").text()).toContain(detail);
    expect(has(wrapper, "error-retry")).toBe(canRetry);
    if (canRetry) {
      await get(wrapper, "error-retry").trigger("click");
      await flushPromises();
      expect(has(wrapper, "s21-results")).toBe(true);
    }
  });

  it("늦게 온 이전 응답이 새 결과를 덮지 않는다", async () => {
    let resolveFirst: (value: LibrarySearchResponse) => void = () => {};
    searchLibrary.mockReturnValueOnce(new Promise((resolve) => (resolveFirst = resolve)));
    const { wrapper } = await mountAt(LibraryView, "/library?q=first");
    expect(has(wrapper, "s21-searching")).toBe(true);

    searchLibrary.mockResolvedValueOnce(found([docResult({ title: "새 결과" })], "second"));
    await submit(wrapper, "second");
    resolveFirst(found([docResult({ title: "늦은 결과" })], "first"));
    await flushPromises();
    expect(get(wrapper, "s21-results").text()).toContain("새 결과");
    expect(get(wrapper, "s21-results").text()).not.toContain("늦은 결과");
  });

  it("문서를 보고 돌아오면 다시 부르지 않고 바로 보여 준다. 같은 말을 다시 보내면 새로 찾는다", async () => {
    const first = await mountAt(LibraryView, "/library?q=deadlock");
    first.wrapper.unmount();
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    expect(has(wrapper, "s21-results")).toBe(true);
    expect(searchLibrary).toHaveBeenCalledTimes(1);
    expect(getLibraryIndex).toHaveBeenCalledTimes(1);

    await get(wrapper, "s21-search").trigger("submit");
    await flushPromises();
    expect(searchLibrary).toHaveBeenCalledTimes(2);
  });

  it("지우면 문서 목록으로 돌아가고, 뒤로 가면 결과가 다시 나온다", async () => {
    const { wrapper, router } = await mountAt(LibraryView, "/library?q=deadlock");
    await get(wrapper, "s21-search-clear").trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='s21-lab']")).toHaveLength(2);

    router.back();
    await flushPromises();
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ q: "deadlock" });
    expect(has(wrapper, "s21-results")).toBe(true);
  });
});

describe("S21 개념 강의 영상", () => {
  const video = {
    youtube_id: "abcdefghijk",
    title: "교착 상태 강의",
    channel: "채널",
    published_at: null,
  };

  it("누를 때만 불러와 카드 안에 보여 주고 다시 누르면 닫는다", async () => {
    getConceptVideos.mockResolvedValue([video]);
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    expect(getConceptVideos).not.toHaveBeenCalled();

    const toggle = get(wrapper, "s21-videos-toggle");
    await toggle.trigger("click");
    await flushPromises();
    expect(getConceptVideos).toHaveBeenCalledWith("deadlock");
    expect(get(wrapper, "s21-videos").text()).toContain("교착 상태 강의");
    expect(toggle.attributes("aria-expanded")).toBe("true");

    await toggle.trigger("click");
    expect(has(wrapper, "s21-videos")).toBe(false);
  });

  it("영상이 없으면 없다고, 못 불러오면 다시 시도하라고 말한다", async () => {
    getConceptVideos.mockRejectedValueOnce(apiError(0, "NETWORK_ERROR")).mockResolvedValue([]);
    const { wrapper } = await mountAt(LibraryView, "/library?q=deadlock");
    await get(wrapper, "s21-videos-toggle").trigger("click");
    await flushPromises();
    expect(get(wrapper, "s21-videos").text()).toContain("불러오지 못했어요");
    await get(wrapper, "s21-videos-retry").trigger("click");
    await flushPromises();
    expect(get(wrapper, "s21-videos").text()).toBe("아직 이 개념의 강의 영상이 없어요.");
  });
});

describe("libraryQuery", () => {
  it("검색어는 공백을 정리하고 100자까지만 쓴다", () => {
    expect(cleanQuery("  a \t b\n")).toBe("a b");
    expect([...cleanQuery("😀".repeat(120))]).toHaveLength(100);
  });

  it("https 주소만 돌려준다", () => {
    expect(httpsUrl("https://example.com/a")).toBe("https://example.com/a");
    for (const bad of ["http://example.com", "javascript:alert(1)", "//example.com", "", null]) {
      expect(httpsUrl(bad)).toBeNull();
    }
  });
});
