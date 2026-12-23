import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import InlineText from "./InlineText.vue";

const render = (text: string) => mount(InlineText, { props: { text } });

describe("InlineText", () => {
  it("코드와 굵게를 꾸미고 기호와 빈칸을 남기지 않는다", () => {
    const wrapper = render("**흐름 제어(`rwnd`)**는 `min(cwnd, rwnd)`로 제한된다.");
    expect(wrapper.text()).toBe("흐름 제어(rwnd)는 min(cwnd, rwnd)로 제한된다.");
    expect(wrapper.findAll("code").map((el) => el.text())).toEqual(["rwnd", "min(cwnd, rwnd)"]);
    expect(wrapper.get("strong").text()).toBe("흐름 제어(rwnd)");
  });

  it("짝이 맞지 않는 기호, 곱셈과 밑줄은 글자 그대로 둔다", () => {
    for (const text of ["2**10과 3*4*5", "닫지 않은 `코드", "SELECT * FROM TIME_WAIT", ""]) {
      const wrapper = render(text);
      expect(wrapper.text()).toBe(text);
      expect(wrapper.find("code, strong, em").exists()).toBe(false);
    }
  });

  it("코드 안의 별표는 굵게로 보지 않는다", () => {
    const wrapper = render("`a ** b`와 `**c**`");
    expect(wrapper.text()).toBe("a ** b와 **c**");
    expect(wrapper.find("strong").exists()).toBe(false);
  });

  it("HTML은 글자로 보여 준다", () => {
    const wrapper = render("<img src=x> `<script>`");
    expect(wrapper.text()).toBe("<img src=x> <script>");
    expect(wrapper.find("img, script").exists()).toBe(false);
  });
});
