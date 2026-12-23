import { readdirSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import PanelSimulator from "./PanelSimulator.vue";

function renderBody(body: string) {
  const wrapper = mount(PanelSimulator, {
    props: { config: { steps: [{ title: "카드", body }] } },
  });
  return wrapper.find("[data-testid='markdown-view']");
}

/**
 * `config`의 단계 카드(오개념 재현 카드 포함) 본문. 퀴즈 문항은 이 화면에 나오지 않는다.
 * 공개하기 전에 깨진 곳을 알 수 있게 draft 실험도 본다.
 */
function panelBodies(): { slug: string; body: string }[] {
  const contentDir = resolve(dirname(fileURLToPath(import.meta.url)), "../../../../../content");
  return ["os", "network", "db", "ds"].flatMap((building) =>
    readdirSync(resolve(contentDir, building))
      .filter((name) => name.endsWith(".md"))
      .flatMap((name) => {
        const source = readFileSync(resolve(contentDir, building, name), "utf-8");
        if (!/^type: panel$/m.test(source)) return [];
        const config = source.split(/^quizzes:/m)[0]!;
        return [...config.matchAll(/^\s+body: (".*")\s*$/gm)].map((m) => ({
          slug: name.replace(/\.md$/, ""),
          body: JSON.parse(m[1]!) as string,
        }));
      }),
  );
}

describe("패널형 실험 본문", () => {
  it("20개 실험의 모든 카드에서 마크다운 기호가 글자로 남지 않는다", () => {
    const bodies = panelBodies();
    expect(new Set(bodies.map((b) => b.slug)).size).toBe(20);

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
