import { readdirSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { fixAdjacentEmphasis } from "./emphasis";
import PanelSimulator from "./PanelSimulator.vue";

function renderBody(body: string) {
  const wrapper = mount(PanelSimulator, {
    props: { config: { steps: [{ title: "카드", body }] } },
  });
  return wrapper.find("[data-testid='markdown-view']");
}

const visible = (text: string) => text.replaceAll("\u2060", "");

describe("fixAdjacentEmphasis — 굵은 글씨 뒤에 조사가 붙은 카드 본문", () => {
  it.each([
    [
      "**아이노드(Index Node)**는 구조체다.",
      "아이노드(Index Node)",
      "아이노드(Index Node)는 구조체다.",
    ],
    ["핵심은 **소유권(Ownership)**이다.", "소유권(Ownership)", "핵심은 소유권(Ownership)이다."],
    ["**흐름 제어(`rwnd`)**는 값이다.", "흐름 제어(rwnd)", "흐름 제어(rwnd)는 값이다."],
    ["**`rm`**은 지운다.", "rm", "rm은 지운다."],
    ["주소**(예: 10.0.0.1)**를 쓴다.", "(예: 10.0.0.1)", "주소(예: 10.0.0.1)를 쓴다."],
  ])("%s", (body, strong, text) => {
    const view = renderBody(body);
    expect(view.findAll("strong").map((el) => visible(el.text()))).toEqual([strong]);
    expect(visible(view.text())).toBe(text);
  });

  it.each([
    "**저널링**은 이미 굵게 나온다.",
    "코드 `a**(b)**c`는 그대로 둔다.",
    "```\nx**(y)**z\n```",
    "2 ** 3은 거듭제곱이다.",
    "이스케이프 \\**(별)**표",
    "짝이 없는 **(별표",
    "앞 문단 **(열림\n\n뒤 문단)**은 다른 문단",
  ])("건드리지 않는다: %j", (source) => {
    expect(fixAdjacentEmphasis(source)).toBe(source);
  });
});

/** `config`의 단계 카드(오개념 재현 카드 포함) 본문. 퀴즈 문항은 이 화면에 나오지 않는다. */
function panelBodies(): { slug: string; body: string }[] {
  const contentDir = resolve(dirname(fileURLToPath(import.meta.url)), "../../../../../content");
  return ["os", "network"].flatMap((building) =>
    readdirSync(resolve(contentDir, building))
      .filter((name) => name.endsWith(".md"))
      .flatMap((name) => {
        const source = readFileSync(resolve(contentDir, building, name), "utf-8");
        if (!/^type: panel$/m.test(source) || !/^status: published$/m.test(source)) return [];
        const config = source.split(/^quizzes:/m)[0]!;
        return [...config.matchAll(/^\s+body: (".*")\s*$/gm)].map((m) => ({
          slug: name.replace(/\.md$/, ""),
          body: JSON.parse(m[1]!) as string,
        }));
      }),
  );
}

describe("공개된 패널형 실험 본문", () => {
  it("10개 실험의 모든 카드에서 마크다운 기호가 글자로 남지 않는다", () => {
    const bodies = panelBodies();
    expect(new Set(bodies.map((b) => b.slug)).size).toBe(10);

    const broken = bodies.filter(({ body }) => {
      const element = renderBody(body).element.cloneNode(true) as HTMLElement;
      const strongCount = element.querySelectorAll("strong").length;
      element.querySelectorAll("code").forEach((code) => code.remove());
      const expectedStrong = (body.replace(/`[^`]*`/g, "").match(/\*\*/g) ?? []).length / 2;
      return /\*\*|`|~~|\]\(/.test(element.textContent ?? "") || strongCount !== expectedStrong;
    });
    expect(broken).toEqual([]);
  });
});
