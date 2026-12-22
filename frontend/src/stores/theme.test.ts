import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { useThemeStore } from "./theme";

const rootTheme = () => document.documentElement.dataset.bsTheme;

describe("theme store", () => {
  beforeEach(() => {
    window.localStorage.clear();
    setActivePinia(createPinia());
  });

  it("저장한 낮·밤 값으로 문서 전체 테마를 정한다", () => {
    window.localStorage.setItem("s10-campus-time", "day");
    useThemeStore();
    expect(rootTheme()).toBe("light");
  });

  it("바꾸면 문서 전체에 바로 적용하고 다음 방문까지 기억한다", () => {
    window.localStorage.setItem("s10-campus-time", "day");
    useThemeStore().toggle();
    expect(rootTheme()).toBe("dark");

    setActivePinia(createPinia());
    expect(useThemeStore().time).toBe("night");
  });
});
