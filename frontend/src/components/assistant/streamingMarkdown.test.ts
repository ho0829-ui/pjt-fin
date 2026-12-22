import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { settleStreamingMarkdown } from "./streamingMarkdown";
import TaMarkdown from "./TaMarkdown.vue";

function render(source: string, streaming = true) {
  return mount(TaMarkdown, { props: { source, streaming } }).find("[data-testid='markdown-view']");
}

describe("settleStreamingMarkdown", () => {
  it.each([
    ["닫히지 않은 굵은 글씨를 닫는다", "답은 **호위 효과(con", "답은 **호위 효과(con**"],
    ["끝 공백 앞에서 닫는다", "답은 **호위 ", "답은 **호위**"],
    ["내용 없는 여는 기호는 숨긴다", "답은 **", "답은"],
    ["반만 온 닫는 기호", "답은 **호위*", "답은 **호위**"],
    ["홀로 온 별표", "답은 *", "답은"],
    ["인라인 코드", "값은 `rwn", "값은 `rwn`"],
    ["굵은 글씨 안의 코드", "**흐름(`rwn", "**흐름(`rwn`**"],
    ["내용 없는 코드", "값은 `", "값은"],
    ["윗줄을 제목으로 바꾸는 - 하나", "이렇게 돼요.\n-", "이렇게 돼요."],
    ["내용 없는 번호", "이렇게 돼요.\n\n1.", "이렇게 돼요."],
    ["앞 항목의 짝 없는 기호는 두고 마지막 항목만", "- **가\n- **나", "- **가\n- **나**"],
    ["표의 마지막 칸", "| a | b |\n| - | - |\n| **가", "| a | b |\n| - | - |\n| **가**"],
  ])("%s", (_name, source, expected) => {
    expect(settleStreamingMarkdown(source)).toBe(expected);
  });

  it.each([
    "",
    "평범한 문장이에요.",
    "**호위 효과(convoy effect)**는 현상이에요.",
    "**가**와 **나**",
    "2 ** 3은 8",
    "코드 `a**b`는 그대로",
    "이스케이프 \\**별",
    "```js\nconst a = b ** c;\nconst s = `x",
    "- ```js\n  a ** b",
  ])("고칠 것이 없으면 그대로 둔다: %j", (source) => {
    expect(settleStreamingMarkdown(source)).toBe(source);
  });
});

describe("TaMarkdown — 스트리밍", () => {
  const answer = [
    "**호위 효과(convoy effect)**는 긴 작업 뒤에 `P2`, `P3`가 밀리는 현상이에요.",
    "",
    "1. **FCFS(선착순)**에서 생겨요.",
    "2. **`SJF`**로 바꾸면 줄어요.",
    "",
    "정리하면:",
    "- 평균 대기 시간이 **길어져요**.",
    "",
    "> **힌트**를 볼까요?",
    "",
    "```js",
    "const wait = start - arrive;",
    "```",
    "끝이에요.",
  ].join("\n");

  /** 한 글자씩 늘려 그리며, 코드 밖에 기호가 보이거나 제목·가로줄이 생긴 순간을 모은다. */
  async function collectFlashes(source: string): Promise<string[]> {
    const flashes: string[] = [];
    const wrapper = mount(TaMarkdown, { props: { source: "", streaming: true } });
    for (let i = 1; i <= source.length; i += 1) {
      await wrapper.setProps({ source: source.slice(0, i) });
      const view = wrapper.find("[data-testid='markdown-view']");
      expect(view.findAll(".ta-caret")).toHaveLength(1);
      const copy = view.element.cloneNode(true) as HTMLElement;
      copy.querySelectorAll("code").forEach((code) => code.remove());
      if (/[*`]/.test(copy.textContent ?? "") || copy.querySelector("h1, h2, hr")) {
        flashes.push(source.slice(Math.max(0, i - 12), i));
      }
    }
    return flashes;
  }

  it("한 글자씩 늘려도 기호가 글자로 보이거나 문단이 제목으로 바뀌지 않고, 커서는 늘 하나다", async () => {
    expect(await collectFlashes(answer)).toEqual([]);
  });

  it.each([
    ["빈 줄", "```js\nconst a = 1;\n\nconst b = 2;\n```\n이 코드는 **값(value)**을 `b`에 넣어요."],
    ["# 주석", "```python\n# 대기 시간\nwait = 3\n```\n이 코드는 **값(value)**을 더해요."],
    ["- 로 시작하는 줄", "```yaml\n- name: P1\n- name: P2\n```\n이 목록은 **순서(order)**예요."],
  ])(
    "코드 안에 %s이 있고 닫힌 바로 다음 줄에 설명이 와도 백틱이 보이지 않는다",
    async (_name, source) => {
      expect(await collectFlashes(source)).toEqual([]);
    },
  );

  it.each([
    ["문단", "앞 문단\n\n마지막 **굵게**", "P"],
    ["목록", "- 하나\n- 둘", "LI"],
    ["코드 블록", "```\nabc\n", "CODE"],
  ])("커서를 마지막 글자 바로 옆에 둔다: %s", (_name, source, parent) => {
    const caret = render(source).find(".ta-caret").element;
    expect(caret.parentElement!.tagName).toBe(parent);
    expect(caret.nextSibling?.textContent?.trim() ?? "").toBe("");
    expect(caret.previousSibling!.textContent!.endsWith("\n")).toBe(false);
  });

  it("커서를 빼면 끝난 답과 같은 HTML이다(끝날 때 글이 움직이지 않음)", () => {
    const streaming = render(answer).element.cloneNode(true) as HTMLElement;
    streaming.querySelector(".ta-caret")!.remove();
    expect(streaming.innerHTML).toBe(render(answer, false).element.innerHTML);
  });

  it("덜 온 이미지·링크·HTML 조각을 한 글자씩 받아도 외부 자원을 요청하는 요소를 만들지 않는다", async () => {
    const hostile =
      '![추적](http://evil.example/p.png) [링크](https://example.com) <img src="http://evil.example/q.png" onerror=alert(1)> <script>x</script> [x](javascript:alert(1))';
    const wrapper = mount(TaMarkdown, { props: { source: "", streaming: true } });
    for (let i = 1; i <= hostile.length; i += 1) {
      await wrapper.setProps({ source: hostile.slice(0, i) });
      const view = wrapper.find("[data-testid='markdown-view']");
      expect(
        view.find("img, script, iframe, link, style, [src], [srcset], [onerror]").exists(),
      ).toBe(false);
      expect(view.findAll("a").every((a) => /^https?:/.test(a.attributes("href") ?? ""))).toBe(
        true,
      );
    }
    expect(render(hostile).find("a[href='https://example.com']").attributes("rel")).toBe(
      "noopener noreferrer",
    );
  });
});
