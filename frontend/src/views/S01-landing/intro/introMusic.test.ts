import { describe, expect, it } from "vitest";

import { INTRO_NOTES } from "./introMusic";
import { BEAT, INTRO } from "./timeline";

const at = (time: number) => INTRO_NOTES.filter((note) => Math.abs(note.at - time) < 0.001);

describe("인트로 음악", () => {
  it("블록이 닿는 순간과 로고가 모인 순간에 큰 북이 울린다", () => {
    const booms = INTRO_NOTES.filter(({ voice }) => voice === "boom").map((note) => note.at);
    expect(booms[0]).toBe(INTRO.impact);
    expect(booms).toHaveLength(2);
    expect(booms[1]).toBe(INTRO.assembled);
  });

  it("장면이 바뀌는 순간이 마디의 첫 박과 맞는다", () => {
    expect(at(INTRO.ignite).length).toBeGreaterThan(0);
    expect(at(INTRO.assemble).length).toBeGreaterThan(0);
    expect(at(INTRO.hop).some(({ voice }) => voice === "whistle")).toBe(true);
  });

  it("연구동 네 곳의 블록이 떠오를 때마다 종이 하나씩 울린다", () => {
    for (let i = 0; i < 4; i += 1) {
      expect(at(INTRO.ignite + (i * BEAT) / 2).some(({ voice }) => voice === "bell")).toBe(true);
    }
  });

  it("인트로가 끝나기 전에 모두 시작한다", () => {
    expect(INTRO_NOTES.every((note) => note.at >= 0 && note.at < INTRO.end)).toBe(true);
  });
});
