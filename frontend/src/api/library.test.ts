import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./client";
import { getLibraryDoc, getLibraryIndex, searchLibrary } from "./library";

describe("도서관 API", () => {
  const get = vi.spyOn(apiClient, "get");

  beforeEach(() => {
    get.mockReset();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("검색은 q와 고른 연구동만 보낸다", async () => {
    const body = { query: "큐", mode: "keyword", results: [] };
    get.mockResolvedValue({ status: 200, headers: {}, data: { data: body, meta: {} } });

    await expect(searchLibrary("큐")).resolves.toEqual(body);
    expect(get).toHaveBeenLastCalledWith("/library/search", { params: { q: "큐" } });

    await searchLibrary("큐", "os");
    expect(get).toHaveBeenLastCalledWith("/library/search", {
      params: { q: "큐", building_slug: "os" },
    });
  });

  it("목록은 buildings를 꺼내고, 문서 slug는 주소에 맞게 바꾼다", async () => {
    get.mockResolvedValue({ status: 200, headers: {}, data: { data: { buildings: [] } } });
    await expect(getLibraryIndex()).resolves.toEqual([]);
    expect(get).toHaveBeenLastCalledWith("/library/docs");

    get.mockResolvedValue({ status: 200, headers: {}, data: { data: { slug: "a/b" } } });
    await expect(getLibraryDoc("a/b")).resolves.toEqual({ slug: "a/b" });
    expect(get).toHaveBeenLastCalledWith("/library/docs/a%2Fb");
  });
});
