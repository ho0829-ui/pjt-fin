import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { getMapSlot, MAP_SLOTS } from "./mapSlots";

const buildingsYamlPath = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "..",
  "..",
  "content",
  "_buildings.yaml",
);

describe("MAP_SLOTS", () => {
  it("matches all 12 map_slot keys in content/_buildings.yaml exactly", () => {
    const yamlText = readFileSync(buildingsYamlPath, "utf8");
    const yamlSlots = [...yamlText.matchAll(/\bmap_slot:\s*([a-z0-9-]+)\b/g)].map((m) => m[1]!);

    expect(yamlSlots).toHaveLength(12);
    expect([...Object.keys(MAP_SLOTS)].sort()).toEqual([...yamlSlots].sort());

    for (const slot of yamlSlots) {
      const pos = getMapSlot(slot);
      expect(pos, `slot ${slot}`).not.toBeNull();
      expect(pos!.x).toBeGreaterThanOrEqual(0);
      expect(pos!.x).toBeLessThanOrEqual(100);
      expect(pos!.y).toBeGreaterThanOrEqual(0);
      expect(pos!.y).toBeLessThanOrEqual(100);
    }
  });

  it("returns null for unknown slots and prototype keys", () => {
    expect(getMapSlot("unknown-99")).toBeNull();
    expect(getMapSlot("constructor")).toBeNull();
    expect(getMapSlot("__proto__")).toBeNull();
  });
});
