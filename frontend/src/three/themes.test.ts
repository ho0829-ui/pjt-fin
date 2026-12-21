import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import * as THREE from "three";
import { describe, expect, it, vi } from "vitest";

import { buildThemeSkin } from "./themes";
import { NEUTRAL_FALLBACK, readCssTokenColor } from "./tokens";
import type { LabThemeKey } from "./types";

const threeDir = resolve(dirname(fileURLToPath(import.meta.url)));

function collectThreeTsFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of readdirSync(dir)) {
    const fullPath = join(dir, entry);
    const stat = statSync(fullPath);
    if (stat.isDirectory()) {
      results.push(...collectThreeTsFiles(fullPath));
    } else if (entry.endsWith(".ts") && !entry.endsWith(".test.ts")) {
      results.push(fullPath);
    }
  }
  return results;
}

describe("Three.js lab theme skins", () => {
  it("4종 연구동 테마가 각각의 CSS 변수·인스턴싱 소품에 매핑되고 밀도 절반 축소가 동작한다", () => {
    const cases: Array<{ theme: LabThemeKey; expectedVar: string }> = [
      { theme: "engine_room", expectedVar: "--color-building-os" },
      { theme: "harbor_post_office", expectedVar: "--color-building-network" },
      { theme: "archive_stacks", expectedVar: "--color-building-db" },
      { theme: "locker_room", expectedVar: "--color-building-ds" },
    ];

    for (const { theme, expectedVar } of cases) {
      const built = buildThemeSkin(theme);
      expect(built.resolvedTheme).toBe(theme);
      expect(built.accentVar).toBe(expectedVar);
      expect(built.instancedMeshes.length).toBeGreaterThan(0);

      for (const mesh of built.instancedMeshes) {
        expect(mesh).toBeInstanceOf(THREE.InstancedMesh);
      }

      const beforeCounts = built.instancedMeshes.map((m) => m.count);
      built.setPropDensity(0.5);
      const afterCounts = built.instancedMeshes.map((m) => m.count);
      for (let i = 0; i < beforeCounts.length; i += 1) {
        expect(afterCounts[i]).toBe(Math.max(1, Math.floor(beforeCounts[i]! * 0.5)));
      }
    }
  });

  it("알 수 없는 테마는 경고를 남기고 중립 스킨을 돌려준다", () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      const built = buildThemeSkin("unknown_theme_xyz");
      expect(built.resolvedTheme).toBe("neutral");
      expect(warnSpy).toHaveBeenCalledTimes(1);
      expect(built.instancedMeshes.length).toBeGreaterThan(0);
    } finally {
      warnSpy.mockRestore();
    }
  });

  it("런타임 CSS 디자인 토큰 값을 읽어 THREE.Color로 변환한다", () => {
    const prev = document.documentElement.style.getPropertyValue("--color-building-os");
    try {
      document.documentElement.style.setProperty("--color-building-os", "hsl(24, 90%, 55%)");
      const built = buildThemeSkin("engine_room");
      const expected = new THREE.Color().setStyle("hsl(24, 90%, 55%)");
      expect(built.accentColor.r).toBeCloseTo(expected.r, 3);
      expect(built.accentColor.g).toBeCloseTo(expected.g, 3);
      expect(built.accentColor.b).toBeCloseTo(expected.b, 3);
    } finally {
      if (prev) {
        document.documentElement.style.setProperty("--color-building-os", prev);
      } else {
        document.documentElement.style.removeProperty("--color-building-os");
      }
    }
  });

  it("src/three/**/*.ts 코드에 HEX·rgb()·0x·hsl() 하드코딩 색상이 없다 (M18·N7)", () => {
    const files = collectThreeTsFiles(threeDir);
    expect(files.length).toBeGreaterThan(0);

    const hexPattern = /#[0-9a-fA-F]{3,8}\b/g;
    const rgbPattern = /\brgba?\s*\(/gi;
    const hexNumberPattern = /\b0x[0-9a-fA-F]{6}\b/g;
    const hslPattern = /\bhsla?\s*\(/gi;

    for (const file of files) {
      const content = readFileSync(file, "utf8");
      const hexMatches = content.match(hexPattern) ?? [];
      const rgbMatches = content.match(rgbPattern) ?? [];
      const hexNumMatches = content.match(hexNumberPattern) ?? [];
      const hslMatches = content.match(hslPattern) ?? [];
      expect(hexMatches, `Found HEX color in ${file}: ${hexMatches.join(", ")}`).toEqual([]);
      expect(rgbMatches, `Found rgb()/rgba() color in ${file}: ${rgbMatches.join(", ")}`).toEqual(
        [],
      );
      expect(hexNumMatches, `Found 0xRRGGBB color in ${file}: ${hexNumMatches.join(", ")}`).toEqual(
        [],
      );
      expect(hslMatches, `Found hsl()/hsla() color in ${file}: ${hslMatches.join(", ")}`).toEqual(
        [],
      );
      // new THREE.Color(1, 0.5, 0)·new THREE.Color("orange")처럼 생성자에 숫자·문자열 색을 넣지 않는다 (n2)
      const colorCtorMatches =
        content.match(/new\s+(?:THREE\.)?Color\s*\(\s*(?:[-+.\d]|["'`])/g) ?? [];
      expect(
        colorCtorMatches,
        `Found literal THREE.Color constructor in ${file}: ${colorCtorMatches.join(", ")}`,
      ).toEqual([]);
      // three 숫자 색 지정(setHSL·setRGB·setHex)으로 팔레트를 복제하지 않는다 (N7)
      const numericSetterMatches = content.match(/\.set(?:HSL|RGB|Hex)\s*\(/g) ?? [];
      expect(
        numericSetterMatches,
        `Found numeric color setter in ${file}: ${numericSetterMatches.join(", ")}`,
      ).toEqual([]);
    }
  });

  it("토큰이 없을 때의 폴백은 무채색 2단계(dark·light)뿐이다 (N7)", () => {
    expect(Object.keys(NEUTRAL_FALLBACK).sort()).toEqual(["dark", "light"]);

    for (const level of ["dark", "light"] as const) {
      const color = readCssTokenColor("--s12-missing-token-for-test", level);
      expect(color.r).toBeCloseTo(NEUTRAL_FALLBACK[level], 5);
      expect(color.g).toBeCloseTo(color.r, 5);
      expect(color.b).toBeCloseTo(color.r, 5);
    }
    expect(NEUTRAL_FALLBACK.dark).toBeLessThan(NEUTRAL_FALLBACK.light);

    // 토큰이 없는 테스트 환경에서 스킨 색은 모두 무채색 폴백에서 나온다 (테마별 HSL 폴백 없음)
    const { accentColor } = buildThemeSkin("engine_room");
    expect(accentColor.r).toBeCloseTo(NEUTRAL_FALLBACK.light, 5);
    expect(accentColor.g).toBeCloseTo(accentColor.r, 5);
    expect(accentColor.b).toBeCloseTo(accentColor.r, 5);
  });
});
