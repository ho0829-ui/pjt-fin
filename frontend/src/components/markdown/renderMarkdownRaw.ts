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

/**
 * 조사가 바로 붙는 문장을 위한 `*` 강조 판정.
 *
 * CommonMark는 `**호위 효과(convoy effect)**는`처럼 닫는 `**` 앞이 문장 부호이고 뒤가 글자면 강조로 닫지 않는다.
 * 띄어쓰기로 단어를 나누는 언어를 가정한 조건이라, 바깥쪽 옆 글자가 한중일 글자일 때만 푼다.
 * - 닫기: 안쪽이 공백이 아니고 바로 뒤가 한중일 글자
 * - 열기: 바로 앞이 한중일 글자이고 안쪽이 공백이 아님. `값*(a+b)`의 곱셈 기호를 강조로 보지 않도록 `**` 이상만 푼다.
 *
 * 이 `md` 인스턴스에만 적용한다(markdown-it의 prototype은 바꾸지 않는다).
 */
class CjkStateInline extends md.inline.State {
  override scanDelims(start: number, canSplitWord: boolean) {
    const scanned = super.scanDelims(start, canSplitWord);
    if (this.src.charCodeAt(start) !== ASTERISK) return scanned;

    const end = start + scanned.length;
    // 서로게이트 쌍(확장 한자)까지 보려고 두 칸씩 읽는다.
    const before = this.src.slice(Math.max(0, start - 2), start);
    const after = this.src.slice(end, Math.min(end + 2, this.posMax));

    if (CJK_AFTER.test(after) && /\S$/.test(before)) scanned.can_close = true;
    if (scanned.length >= 2 && CJK_BEFORE.test(before) && /^\S/.test(after)) {
      scanned.can_open = true;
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
