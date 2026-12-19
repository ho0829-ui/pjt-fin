import createDOMPurify from "dompurify";

import { renderMarkdownRaw } from "./renderMarkdownRaw";

export { renderMarkdownRaw };

let purifyInstance: ReturnType<typeof createDOMPurify> | null = null;

function getPurify(): ReturnType<typeof createDOMPurify> {
  if (purifyInstance) return purifyInstance;
  purifyInstance = typeof window !== "undefined" ? createDOMPurify(window) : createDOMPurify;
  return purifyInstance;
}

export function sanitizeRenderedHtml(rawHtml: string): string {
  return getPurify().sanitize(rawHtml, {
    ADD_ATTR: ["target", "rel"],
  });
}

export function renderSafeMarkdown(source: string): string {
  return sanitizeRenderedHtml(renderMarkdownRaw(source));
}
