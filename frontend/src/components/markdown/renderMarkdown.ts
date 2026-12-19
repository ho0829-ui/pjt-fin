import createDOMPurify from "dompurify";
import MarkdownIt from "markdown-it";

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: false,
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

let purifyInstance: ReturnType<typeof createDOMPurify> | null = null;

function getPurify(): ReturnType<typeof createDOMPurify> {
  if (purifyInstance) return purifyInstance;
  purifyInstance = typeof window !== "undefined" ? createDOMPurify(window) : createDOMPurify;
  return purifyInstance;
}

export function renderMarkdownRaw(source: string): string {
  return md.render(source || "");
}

export function sanitizeRenderedHtml(rawHtml: string): string {
  return getPurify().sanitize(rawHtml, {
    ADD_ATTR: ["target", "rel"],
  });
}

export function renderSafeMarkdown(source: string): string {
  return sanitizeRenderedHtml(renderMarkdownRaw(source));
}
