import { describe, expect, it } from "vitest";

import { CAMPUS_GAMES } from "./campusPaths";
import { createCampusSports } from "./campusSports";

function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

describe("campusSports", () => {
  it("농구는 농구 코트에서, 풋살은 골키퍼를 두고 풋살장에서 한다", () => {
    const { players, balls } = createCampusSports(seeded(1));
    expect(balls.map(({ sport }) => sport)).toEqual(["basketball", "basketball", "futsal"]);
    expect(players.filter(({ sport }) => sport === "basketball")).toHaveLength(14);
    expect(players.filter(({ sport }) => sport === "futsal")).toHaveLength(10);
  });

  it.each([1, 9, 30])("선수와 공이 경기장을 벗어나지 않고 경기가 계속된다 (시드 %i)", (seed) => {
    const sports = createCampusSports(seeded(seed));
    const actions = new Set<string>();
    const reached = CAMPUS_GAMES.map(() => ({ low: 0, high: 0 }));
    let fastest = 0;
    let closest = Infinity;
    let crowded = 0;
    let last = sports.balls.map((ball) => ({ ...ball }));
    for (let frame = 0; frame < 6000; frame += 1) {
      sports.step(0.05);
      let first = 0;
      CAMPUS_GAMES.forEach(({ x, z, halfWidth, goal, players: count, sport }, g) => {
        const total = (count + (sport === "futsal" ? 1 : 0)) * 2;
        const team = sports.players.slice(first, first + total);
        first += total;
        const ball = sports.balls[g]!;
        fastest = Math.max(fastest, Math.hypot(ball.x - last[g]!.x, ball.z - last[g]!.z) / 0.05);
        reached[g]!.low = Math.min(reached[g]!.low, ball.z - z);
        reached[g]!.high = Math.max(reached[g]!.high, ball.z - z);
        if (Math.abs(ball.x - x) > halfWidth + 1 || Math.abs(ball.z - z) > goal + 1) {
          throw new Error(`공이 밖으로 나감: ${ball.x}, ${ball.z}`);
        }
        team.forEach((player, i) => {
          actions.add(player.action);
          if (!Number.isFinite(player.x + player.z + player.dx + player.dz + ball.y)) {
            throw new Error("좌표가 사라짐");
          }
          if (Math.abs(player.x - x) > halfWidth + 0.01 || Math.abs(player.z - z) > goal) {
            throw new Error(`선수가 밖으로 나감: ${player.x}, ${player.z}`);
          }
          for (const other of team.slice(i + 1)) {
            const gap = Math.hypot(other.x - player.x, other.z - player.z);
            closest = Math.min(closest, gap);
            if (gap < 0.7) crowded += 1;
          }
        });
      });
      last = sports.balls.map((ball) => ({ ...ball }));
    }
    // 양쪽 골대를 모두 오간다.
    CAMPUS_GAMES.forEach(({ goal }, g) => {
      expect(reached[g]!.high).toBeGreaterThan(goal * 0.8);
      expect(reached[g]!.low).toBeLessThan(-goal * 0.8);
    });
    expect([...actions].sort()).toEqual(["cheer", "defend", "dribble", "kick", "run", "throw"]);
    // 공이 순간이동하지 않는다.
    expect(fastest).toBeLessThan(16);
    expect({ closest: closest > 0.45, crowded: crowded < 20 }).toEqual({
      closest: true,
      crowded: true,
    });
  });
});
