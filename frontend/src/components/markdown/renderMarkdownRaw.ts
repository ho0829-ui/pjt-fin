import MarkdownIt from "markdown-it";

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: false,
});

/**
 * CommonMark는 `**프로세스(Process)**가`처럼 문장부호로 끝난 굵은 글씨 뒤에 글자가 바로 붙으면
 * 닫는 표시로 보지 않는다. 조사가 붙는 한국어에서는 늘 생기므로 이 경우도 닫을 수 있게 한다.
 */
md.inline.ruler.before("emphasis", "strong_before_hangul", (state, silent) => {
  const { src, pos } = state;
  if (!src.startsWith("**", pos)) return false;
  const match = /^\*\*(?![\s*])([^*\n]*[^\s*\p{L}\p{N}])\*\*(?=\p{Script=Hangul})/u.exec(
    src.slice(pos),
  );
  if (!match) return false;
  if (!silent) {
    const max = state.posMax;
    state.push("strong_open", "strong", 1).markup = "**";
    state.pos = pos + 2;
    state.posMax = pos + 2 + match[1]!.length;
    state.md.inline.tokenize(state);
    state.posMax = max;
    state.push("strong_close", "strong", -1).markup = "**";
  }
  state.pos = pos + match[0].length;
  return true;
});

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
