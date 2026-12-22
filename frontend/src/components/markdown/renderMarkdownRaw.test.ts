import { mount } from "@vue/test-utils";
import MarkdownIt from "markdown-it";
import { describe, expect, it } from "vitest";

import MarkdownView from "./MarkdownView.vue";
import { renderMarkdownRaw } from "./renderMarkdownRaw";

function renderView(source: string) {
  return mount(MarkdownView, { props: { source } }).find("[data-testid='markdown-view']");
}

describe("renderMarkdownRaw — 조사가 바로 붙은 강조", () => {
  it.each([
    [
      "**아이노드(Index Node)**는 구조체다.",
      ["아이노드(Index Node)"],
      "아이노드(Index Node)는 구조체다.",
    ],
    ["핵심은 **소유권(Ownership)**이다.", ["소유권(Ownership)"], "핵심은 소유권(Ownership)이다."],
    ["**흐름 제어(`rwnd`)**는 값이다.", ["흐름 제어(rwnd)"], "흐름 제어(rwnd)는 값이다."],
    ["**`rm`**은 지운다.", ["rm"], "rm은 지운다."],
    ["주소**(예: 10.0.0.1)**를 쓴다.", ["(예: 10.0.0.1)"], "주소(예: 10.0.0.1)를 쓴다."],
    ["값**(예시)**", ["(예시)"], "값(예시)"],
    [
      "**50%**가 **“대기”**로, **가**(나)**다**",
      ["50%", "“대기”", "가", "다"],
      "50%가 “대기”로, 가(나)다",
    ],
    [
      "**호위 효과(convoy effect)**는 **FCFS(선착순)**에서 생기고 **SJF**로 줄인다.",
      ["호위 효과(convoy effect)", "FCFS(선착순)", "SJF"],
      "호위 효과(convoy effect)는 FCFS(선착순)에서 생기고 SJF로 줄인다.",
    ],
    ["**用語(term)**は **𠮷(x)**𠮷", ["用語(term)", "𠮷(x)"], "用語(term)は 𠮷(x)𠮷"],
  ])("굵게: %s", (source, strong, text) => {
    const view = renderView(source);
    expect(view.findAll("strong").map((el) => el.text())).toEqual(strong);
    // 복사했을 때 섞이는 숨은 문자가 없어야 하므로 글자를 그대로 비교한다.
    expect(view.text()).toBe(text);
  });

  it("기울임과, 굵은 글씨와 섞인 기울임도 닫는다", () => {
    expect(renderMarkdownRaw("*기울임(x)*은")).toBe("<p><em>기울임(x)</em>은</p>\n");
    expect(renderMarkdownRaw("**굵게 *기울임(x)*은(y)**는")).toBe(
      "<p><strong>굵게 <em>기울임(x)</em>은(y)</strong>는</p>\n",
    );
    expect(renderMarkdownRaw("***둘 다(x)***는")).toBe(
      "<p><em><strong>둘 다(x)</strong></em>는</p>\n",
    );
  });

  it.each([
    ["(*기울임(x)*은)", "(<em>기울임(x)</em>은)"],
    ["“*기울임(x)*은”", "“<em>기울임(x)</em>은”"],
    ["*가(x)*와 *나(y)*는", "<em>가(x)</em>와 <em>나(y)</em>는"],
    ["*가 **나** 다(x)*는", "<em>가 <strong>나</strong> 다(x)</em>는"],
    ["*“대기”*는", "<em>“대기”</em>는"],
    ['**"대기"**는 *"준비"*와', "<strong>&quot;대기&quot;</strong>는 <em>&quot;준비&quot;</em>와"],
    ["[*링크(x)*는](/a) *밖(y)*은", '<a href="/a"><em>링크(x)</em>는</a> <em>밖(y)</em>은'],
    ["첫 줄\n*기울임(x)*은", "첫 줄\n<em>기울임(x)</em>은"],
  ])("별표 하나도 단어 첫머리에서 열리면 닫는다: %j", (source, html) => {
    expect(renderMarkdownRaw(source)).toBe(`<p>${html}</p>\n`);
  });

  it("목록·표·인용·링크 안에서도 굵게 나온다", () => {
    const view = renderView(
      [
        "- **항목(item)**은 하나",
        "",
        "| 이름 | 뜻 |",
        "| --- | --- |",
        "| **셀(cell)**은 | 값**(예시)**|",
        "",
        "> **인용(quote)**은 하나",
        "",
        "[**링크(link)**는](https://example.com)",
      ].join("\n"),
    );
    expect(view.find("li strong").text()).toBe("항목(item)");
    expect(view.findAll("td strong").map((el) => el.text())).toEqual(["셀(cell)", "(예시)"]);
    expect(view.find("blockquote strong").text()).toBe("인용(quote)");
    expect(view.find("a strong").text()).toBe("링크(link)");
    expect(view.text()).not.toContain("*");
  });
});

describe("renderMarkdownRaw — 원래 결과가 바뀌지 않는다", () => {
  const plain = new MarkdownIt({ html: false, linkify: true, breaks: false });

  it.each([
    "**저널링**은 이미 굵게 나온다.",
    "코드 `a**(b)**c`는 그대로 둔다.",
    "코드 `**용어(x)**는`도 그대로 둔다.",
    "```\nx**(y)**z\n**용어(x)**는\n```",
    "    **용어(x)**는",
    "2 ** 3은 거듭제곱이다.",
    "2**3**4와 a*b*c",
    "값*(a+b)*계수",
    "1,000원*이고 배송은 무료예요. (*부가세 별도)",
    "반환시간 = (완료-도착)*개수, 대기 = (반환-실행)*개수",
    "(*포인터)와 (*함수)",
    "높이*너비(cm)*깊이",
    '가격*은 할인가(원)예요. ("*부가세 별도")',
    "(**포인터)와 (**함수)",
    "*강조* 다음의 (완료-도착)*개수",
    "[*링크](/a) (완료-도착)*개수",
    "이스케이프 \\**(별)**표",
    "\\*\\*용어(x)\\*\\*는",
    "짝이 없는 **(별표",
    "**용어(영문",
    "**용어(영문)",
    "**용어(영문)*",
    "** 용어(x) **는",
    "앞 문단 **(열림\n\n뒤 문단)**은 다른 문단",
    "**term(x)**s and foo**(bar)**baz",
    "__용어(x)__는 snake_case_이름",
  ])("%j", (source) => {
    expect(renderMarkdownRaw(source)).toBe(plain.render(source));
  });

  it("markdown-it의 다른 인스턴스에는 영향을 주지 않는다", () => {
    expect(new MarkdownIt().render("**용어(x)**는")).toBe("<p>**용어(x)**는</p>\n");
  });
});
