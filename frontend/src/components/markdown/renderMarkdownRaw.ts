import MarkdownIt from "markdown-it";

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: false,
});

/** 한글·한자·가나 글자(문장 부호 제외) */
const CJK_BEFORE = /[\p{Script=Hangul}\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]$/u;
const CJK_AFTER = /^[\p{Script=Hangul}\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u;
const ASTERISK = 0x2a;
const OPENING_PUNCTUATION = /^[\p{Ps}\p{Pi}]$/u;

/** `index` 바로 앞이 여는 괄호나 여는 따옴표인지. 곧은 따옴표는 그 앞이 비었거나 여는 괄호일 때 여는 것으로 본다. */
function followsOpening(src: string, index: number): boolean {
  const char = src.charAt(index - 1);
  if (OPENING_PUNCTUATION.test(char)) return true;
  if (char !== '"' && char !== "'") return false;
  const outer = src.charAt(index - 2);
  return !/\S/.test(outer) || OPENING_PUNCTUATION.test(outer);
}

/**
 * 조사가 바로 붙는 문장을 위한 `*` 강조 판정.
 *
 * CommonMark는 `**호위 효과(convoy effect)**는`처럼 닫는 `**` 앞이 문장 부호이고 뒤가 글자면 강조로 닫지 않는다.
 * 띄어쓰기로 단어를 나누는 언어를 가정한 조건이라, 바깥쪽 옆 글자가 한중일 글자일 때만 푼다.
 * - 닫기: 바로 뒤가 한중일 글자이고, 바로 앞이 공백·여는 괄호·여는 따옴표가 아님(`(*포인터)`).
 *   별표 하나는 곱셈·각주와 헷갈리므로, 짝이 될 여는 `*`가 줄 첫머리·공백·여는 괄호나 따옴표 뒤에 있을 때만 푼다.
 * - 열기: 바로 앞이 한중일 글자이고 안쪽이 공백이 아님. `값*(a+b)`의 곱셈 기호를 강조로 보지 않도록 `**` 이상만 푼다.
 *
 * 이 `md` 인스턴스에만 적용한다(markdown-it의 prototype은 바꾸지 않는다).
 */
class CjkStateInline extends md.inline.State {
  /**
   * 별표 하나와 짝이 될 수 있는 마지막 여는 `*`가 단어 첫머리에 있었는지.
   * 링크 안팎은 `delimiters` 배열이 다르므로 배열별로 기억한다.
   */
  private readonly openerStartsWord = new WeakMap<object, boolean>();

  override scanDelims(start: number, canSplitWord: boolean) {
    const scanned = super.scanDelims(start, canSplitWord);
    if (this.src.charCodeAt(start) !== ASTERISK) return scanned;

    const end = start + scanned.length;
    // 서로게이트 쌍(확장 한자)까지 보려고 두 칸씩 읽는다.
    const before = this.src.slice(Math.max(0, start - 2), start);
    const after = this.src.slice(end, Math.min(end + 2, this.posMax));
    const opensAfter = followsOpening(this.src, start);

    if (
      CJK_AFTER.test(after) &&
      /\S$/.test(before) &&
      !opensAfter &&
      (scanned.length > 1 || this.openerStartsWord.get(this.delimiters) === true)
    ) {
      scanned.can_close = true;
    }
    if (scanned.length >= 2 && CJK_BEFORE.test(before) && /^\S/.test(after)) {
      scanned.can_open = true;
    }
    // `**`는 별표 하나의 짝이 아니다(`*가 **나** 다(x)*는`).
    if (scanned.can_open && scanned.length !== 2) {
      this.openerStartsWord.set(this.delimiters, !/\S$/.test(before) || opensAfter);
    }
    return scanned;
  }
}
md.inline.State = CjkStateInline;

const defaultLinkOpen =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));

function isExternalHref(href: string): boolean {
  return /^https?:\/\//i.test(href) || href.startsWith("//");
}

md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx];
  const href = String(token?.attrGet("href") ?? "");
  if (token && isExternalHref(href)) {
    token.attrSet("target", "_blank");
    token.attrSet("rel", "noopener noreferrer");
  }
  return defaultLinkOpen(tokens, idx, options, env, self);
};

export function renderMarkdownRaw(source: string): string {
  return md.render(source || "");
}
