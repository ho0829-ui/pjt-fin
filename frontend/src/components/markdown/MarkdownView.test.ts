import { mount } from "@vue/test-utils";
import DOMPurify from "dompurify";
import { describe, expect, it } from "vitest";

import MarkdownView from "./MarkdownView.vue";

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
});
