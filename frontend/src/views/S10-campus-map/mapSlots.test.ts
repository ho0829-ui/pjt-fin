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

  it("pins all 12 slot coordinates (campus-day-v1.webp)", () => {
    expect(MAP_SLOTS).toStrictEqual({
      "lab-1": { x: 31.5, y: 34 },
      "lab-2": { x: 68.5, y: 33.5 },
      "lab-3": { x: 22.5, y: 83 },
      "lab-4": { x: 73.8, y: 83 },
      "lab-5": { x: 87, y: 24 },
      "facility-1": { x: 50, y: 43 },
      "facility-2": { x: 50, y: 78 },
      "facility-3": { x: 38.3, y: 58 },
      "facility-4": { x: 22.5, y: 54.5 },
      "facility-5": { x: 61, y: 58 },
      "facility-6": { x: 73.6, y: 54.5 },
      "facility-7": { x: 91, y: 56 },
    });
  });

  it("returns null for unknown slots and prototype keys", () => {
    expect(getMapSlot("unknown-99")).toBeNull();
    expect(getMapSlot("constructor")).toBeNull();
    expect(getMapSlot("__proto__")).toBeNull();
  });
});
