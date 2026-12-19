import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const srcDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const tokensCssPath = resolve(srcDir, "styles", "tokens.css");
const mainCssPath = resolve(srcDir, "styles", "main.css");

function collectVueFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of readdirSync(dir)) {
    const fullPath = join(dir, entry);
    const stat = statSync(fullPath);
    if (stat.isDirectory()) {
      results.push(...collectVueFiles(fullPath));
    } else if (entry.endsWith(".vue")) {
      results.push(fullPath);
    }
  }
  return results;
}

describe("design tokens", () => {
  it("defines all 12 building colors, 10 neutral colors, panel tokens, and fonts in tokens.css", () => {
    const css = readFileSync(tokensCssPath, "utf8").toLowerCase();

    const expectedVars: Record<string, string> = {
      "--color-building-os": "#f28c38",
      "--color-building-network": "#3b8beb",
      "--color-building-db": "#2fb57a",
      "--color-building-ds": "#9b6be8",
      "--color-building-control-room": "#22c7d6",
      "--color-building-hall": "#ffc24b",
      "--color-building-my-lab": "#dde6f0",
      "--color-building-library": "#d8bc8e",
      "--color-building-lounge": "#f07167",
      "--color-building-conference": "#df67ad",
      "--color-building-interview-hall": "#a69e92",
      "--color-building-arch": "#788da4",
      "--color-base": "#0c1016",
      "--color-device": "#10151c",
      "--color-device-frame": "#262c35",
      "--color-card": "#1a2230",
      "--color-line": "#2c3746",
      "--color-ink-strong": "#f4f6f8",
      "--color-ink": "#c9d1d9",
      "--color-ink-muted": "#a3adb9",
      "--color-ink-subtle": "#8b96a3",
      "--color-live": "#4ade80",
      "--panel-bg": "rgba(12, 16, 22, 0.85)",
      "--panel-border": "rgba(255, 255, 255, 0.12)",
      "--panel-radius": "12px",
    };

    for (const [name, value] of Object.entries(expectedVars)) {
      expect(css).toContain(`${name}: ${value};`);
    }

    expect(css).toContain("--font-heading:");
    expect(css).toContain("--font-body:");
    expect(css).toContain("--font-mono:");
  });

  it("maps Bootstrap .card variables to design tokens in main.css", () => {
    const mainCss = readFileSync(mainCssPath, "utf8");
    expect(mainCss).toMatch(
      /\.card\s*\{[^}]*--bs-card-bg:\s*var\(--color-card\);[^}]*--bs-card-border-color:\s*var\(--color-line\);[^}]*\}/s,
    );
  });

  it("forbids hardcoded HEX or rgb() colors inside src/**/*.vue files", () => {
    const vueFiles = collectVueFiles(srcDir);
    expect(vueFiles.length).toBeGreaterThan(0);

    const hexPattern = /#[0-9a-fA-F]{3,8}\b/g;
    const rgbPattern = /\brgba?\s*\(/gi;

    for (const file of vueFiles) {
      const content = readFileSync(file, "utf8");
      const hexMatches = content.match(hexPattern) ?? [];
      const rgbMatches = content.match(rgbPattern) ?? [];
      expect(hexMatches, `Found HEX color in ${file}: ${hexMatches.join(", ")}`).toEqual([]);
      expect(rgbMatches, `Found rgb()/rgba() color in ${file}: ${rgbMatches.join(", ")}`).toEqual(
        [],
      );
    }
  });
});
