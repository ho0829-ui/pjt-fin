import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// jsdom은 SFC의 scoped 스타일을 계산하지 않으므로 규칙을 직접 읽는다(campusMapStyles.test.ts와 같은 방식).
const here = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(resolve(here, "TaMarkdown.vue"), "utf8").match(
  /<style scoped>([\s\S]*?)<\/style>/,
)![1]!;

/** 마지막으로 적용되는 규칙의 글자 크기(em) */
function headingSize(level: number): number | null {
  let size: number | null = null;
  for (const [, selectors, body] of css.matchAll(/([^{}]+)\{([^}]*)\}/g)) {
    if (!selectors!.includes(`:deep(h${level})`)) continue;
    const match = body!.match(/font-size:\s*([\d.]+)em/);
    if (match) size = Number(match[1]);
  }
  return size;
}

describe("조교 답의 제목 크기", () => {
  it("모든 제목이 본문보다 조금만 크고, 아래 단계가 위 단계보다 크지 않다", () => {
    const sizes = [1, 2, 3, 4, 5, 6].map(headingSize);
    for (const size of sizes) {
      expect(size).not.toBeNull();
      expect(size!).toBeGreaterThan(1);
      expect(size!).toBeLessThanOrEqual(1.25);
    }
    expect([...sizes].sort((a, b) => b! - a!)).toEqual(sizes);
  });
});
