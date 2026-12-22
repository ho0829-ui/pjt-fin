import { mount } from "@vue/test-utils";
import DOMPurify from "dompurify";
import { describe, expect, it, vi } from "vitest";

import MarkdownView from "./MarkdownView.vue";
import { sanitizeRenderedHtml } from "./renderMarkdown";
import * as rawMarkdownModule from "./renderMarkdownRaw";

describe("MarkdownView", () => {
  it("마크다운을 렌더링하고 <script> 및 onerror 속성을 실행 불가능하게 제거한다", () => {
    const source = [
      "## 제목",
      "",
      "<script>window.__xss = true</script>",
      '<img src="x" onerror="alert(1)" />',
      "[위험 링크](javascript:alert(1))",
    ].join("\n");

    const wrapper = mount(MarkdownView, { props: { source } });
    const container = wrapper.find("[data-testid='markdown-view']");

    expect(container.find("h2").text()).toBe("제목");
    expect(container.find("script").exists()).toBe(false);
    expect(container.find("img").exists()).toBe(false);
    expect(container.find("[onerror]").exists()).toBe(false);
    expect(container.find("a").exists()).toBe(false);
    expect(container.element.innerHTML).not.toContain("<script");
    expect(container.element.innerHTML).not.toContain("<img");
  });

  it("괄호로 끝난 굵은 글씨 뒤에 조사가 붙어도 별표가 남지 않는다", () => {
    const wrapper = mount(MarkdownView, {
      props: {
        source: "실행되면 **프로세스(Process)**가 된다. **`PCB`(블록)**를 만든다. 2 ** 3 ** 4",
      },
    });
    expect(wrapper.findAll("strong").map((el) => el.text())).toEqual([
      "프로세스(Process)",
      "PCB(블록)",
    ]);
    expect(wrapper.find("strong code").text()).toBe("PCB");
    expect(wrapper.text()).toContain("2 ** 3 ** 4");
  });

  it("외부 링크에 target=_blank 와 rel=noopener noreferrer를 붙인다", () => {
    const source = "참고: [Wikipedia](https://en.wikipedia.org/wiki/CPU) 및 [내부](/labs/os)";
    const wrapper = mount(MarkdownView, { props: { source } });

    const links = wrapper.findAll("a");
    expect(links).toHaveLength(2);

    expect(links[0]!.attributes("href")).toBe("https://en.wikipedia.org/wiki/CPU");
    expect(links[0]!.attributes("target")).toBe("_blank");
    expect(links[0]!.attributes("rel")).toBe("noopener noreferrer");

    expect(links[1]!.attributes("href")).toBe("/labs/os");
    expect(links[1]!.attributes("target")).toBeUndefined();
  });

  it("전역 DOMPurify 기본 인스턴스의 sanitize 결과를 오염시키지 않는다", () => {
    mount(MarkdownView, { props: { source: "[외부](https://example.com)" } });

    const otherSanitized = DOMPurify.sanitize('<a href="https://other.example">o</a>');
    expect(otherSanitized).not.toContain('target="_blank"');
    expect(otherSanitized).not.toContain('rel="noopener noreferrer"');
  });

  it("정화 단계(sanitizeRenderedHtml)는 위험한 HTML 원문을 직접 받아도 script·onerror·onload·javascript:를 제거한다", () => {
    const dirty = [
      "<p>안전</p>",
      "<script>window.__pwn = 1</script>",
      '<img src="x" onerror="alert(1)" />',
      '<svg onload="alert(2)"></svg>',
      '<a href="javascript:alert(3)">click</a>',
    ].join("");

    const clean = sanitizeRenderedHtml(dirty);
    expect(clean).toContain("<p>안전</p>");
    expect(clean).not.toContain("<script");
    expect(clean).not.toContain("onerror");
    expect(clean).not.toContain("onload");
    expect(clean).not.toContain("javascript:");
  });

  it("renderMarkdownRaw가 위험한 HTML을 반환해도 MarkdownView 출력에서는 정화되어 제거된다", () => {
    const spy = vi
      .spyOn(rawMarkdownModule, "renderMarkdownRaw")
      .mockReturnValue(
        '<p>본문</p><script>window.__m10b = 1</script><img src="x" onerror="alert(1)" /><a href="javascript:alert(2)">bad</a>',
      );
    try {
      const wrapper = mount(MarkdownView, { props: { source: "ignored" } });
      const html = wrapper.find("[data-testid='markdown-view']").element.innerHTML;

      expect(html).toContain("<p>본문</p>");
      expect(html).not.toContain("<script");
      expect(html).not.toContain("onerror");
      expect(html).not.toContain("javascript:");
    } finally {
      spy.mockRestore();
    }
  });
});
