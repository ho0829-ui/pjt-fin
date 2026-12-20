import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

/*
 * jsdom은 레이아웃을 계산하지 않는다. 그래서 모바일 여백(Minor 1)·포커스 표시(Nit 4)·
 * 비활성 원형 마커(Minor 2)는 SFC의 스타일 규칙을 직접 읽어 회귀를 막는다.
 * 실제 겹침 수치는 실서버(375×812, 320×640)에서 확인했다.
 */
const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(resolve(here, name), "utf8");

function styleBlock(source: string): string {
  const match = source.match(/<style scoped>([\s\S]*?)<\/style>/);
  expect(match, "scoped style block").not.toBeNull();
  return match![1]!;
}

function mobileBlocks(css: string): string {
  const blocks = [...css.matchAll(/@media \(max-width: 767\.98px\) \{([\s\S]*?)\n\}/g)];
  return blocks.map((m) => m[1]!).join("\n");
}

function rule(css: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = css.match(new RegExp(`(?:^|\\n)\\s*${escaped}\\s*\\{([^}]*)\\}`));
  expect(match, `rule ${selector}`).not.toBeNull();
  return match![1]!;
}

describe("S10 style guards", () => {
  it("reserves mobile bottom space larger than the fixed terminal button (Minor 1)", () => {
    const css = styleBlock(read("CampusMapView.vue"));

    const fab = rule(css, ".campus-terminal-fab");
    const fabBottom = fab.match(/bottom:\s*calc\(([\d.]+)rem \+ env\(safe-area-inset-bottom\)\)/);
    expect(fabBottom, "fab bottom").not.toBeNull();

    const viewport = rule(mobileBlocks(css), ".campus-map-viewport");
    const padding = viewport.match(
      /padding-bottom:\s*calc\(var\(--touch-min\) \+ ([\d.]+)rem \+ env\(safe-area-inset-bottom\)\)/,
    );
    expect(padding, "mobile viewport padding-bottom").not.toBeNull();

    // 버튼이 차지하는 높이(bottom + --touch-min)보다 최소 1rem 더 여백을 둔다
    const fabBottomRem = Number(fabBottom![1]);
    const paddingExtraRem = Number(padding![1]);
    expect(paddingExtraRem - fabBottomRem).toBeGreaterThanOrEqual(1);
  });

  it("gives the terminal button a visible focus outline (Nit 4)", () => {
    const css = styleBlock(read("CampusMapView.vue"));
    const focus = rule(css, ".campus-terminal-btn:focus-visible");
    expect(focus).toContain("outline: 2px solid var(--color-ink-strong)");
    expect(focus).toContain("outline-offset: 2px");
  });

  it("draws mobile inactive markers without fading and with a light outer ring (Minor 2)", () => {
    const css = styleBlock(read("BuildingPin.vue"));
    const mobile = mobileBlocks(css);

    const inactive = rule(mobile, ".campus-pin--inactive");
    expect(inactive).toContain("filter: none");
    expect(inactive).toContain("opacity: 1");

    const dot = rule(mobile, ".campus-pin--inactive .campus-pin__dot");
    expect(dot).toContain("border: 2px dashed var(--pin-accent)");
    expect(dot).toMatch(/box-shadow:\s*0 0 0 2px var\(--color-ink-strong\)/);

    // 모바일 터치 영역은 44px(--touch-min) 그대로
    const pin = rule(mobile, ".campus-pin");
    expect(pin).toContain("width: var(--touch-min)");
    expect(pin).toContain("height: var(--touch-min)");

    // 데스크톱 비활성 핀 표현은 그대로 둔다
    const desktopInactive = rule(css, ".campus-pin--inactive");
    expect(desktopInactive).toContain("filter: saturate(0.45)");
    expect(desktopInactive).toContain("opacity: 0.85");
  });
});
