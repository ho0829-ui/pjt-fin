import { describe, expect, it } from "vitest";

import {
  countLost,
  countRtts,
  pendingPackets,
  RENO_START,
  renoNext,
  runReno,
  sendRound,
  type TcpRound,
  type TcpTrouble,
} from "./engine";

const NARROW = { slots: 8, rwnd: 16 };
const mine = (cwnd: number) => ({ cwnd, ssthresh: null, phase: null });

/** Reno에 맡기되, 정한 차례(0부터)에 사고를 낸다. */
function renoWith(troubles: Record<number, TcpTrouble>, count: number, route = NARROW): TcpRound[] {
  const rounds: TcpRound[] = [];
  for (let i = 0; i < count; i++) {
    const last = rounds.at(-1);
    rounds.push(sendRound(rounds, route, last ? renoNext(last) : RENO_START, troubles[i] ?? null));
  }
  return rounds;
}

describe("TCP Reno 엔진", () => {
  it("느린 시작은 RTT마다 두 배, ssthresh부터는 1씩 늘리고, 넘치면 절반으로 줄인다", () => {
    const rounds = runReno(NARROW);
    expect(rounds.map(({ cwnd }) => cwnd)).toEqual([1, 2, 4, 8, 9, 4, 5, 6, 7]);
    expect(rounds.map(({ phase }) => phase)).toEqual([
      "slow-start",
      "slow-start",
      "slow-start",
      "avoidance",
      "avoidance",
      "recovery",
      "avoidance",
      "avoidance",
      "avoidance",
    ]);
    expect([countRtts(rounds), countLost(rounds)]).toEqual([9, 1]);
    expect(pendingPackets(rounds)).toEqual([]);
  });

  it("라우터가 조금 넘치면 같은 ACK가 3번 더 오고, 잃은 것부터 다시 보낸다", () => {
    const rounds = runReno(NARROW);
    const spilled = rounds[4]!;
    expect(spilled.lost).toEqual([{ seq: 21, why: "router" }]);
    expect(spilled.acks).toEqual([17, 18, 19, 20, 21, 21, 21, 21]);
    expect(spilled.signal).toBe("dup-ack");
    expect(rounds[5]).toMatchObject({ cwnd: 4, ssthresh: 4, sent: [21, 25, 26, 27] });
    expect(rounds[5]!.acks).toEqual([25, 26, 27, 28]);
  });

  it("많이 넘치면 뒤따라온 것까지 떨어져 타임아웃이 나고 한 RTT를 더 기다린다", () => {
    const round = sendRound([], NARROW, mine(16));
    expect(round.lost.map(({ seq }) => seq)).toEqual([9, 10, 11, 12, 13, 14, 15, 16]);
    expect(round.signal).toBe("timeout");
    expect(countRtts([round])).toBe(2);
    expect(sendRound([], NARROW, mine(11)).signal).toBe("dup-ack");
    expect(sendRound([], NARROW, mine(12)).signal).toBe("timeout");
  });

  it("보내는 수는 min(cwnd, rwnd)다. rwnd가 4면 길이 비어도 4개를 넘지 않는다", () => {
    const rounds = runReno({ slots: 12, rwnd: 4 });
    expect(Math.max(...rounds.map(({ sent }) => sent.length))).toBe(4);
    expect(rounds[3]).toMatchObject({ cwnd: 8, sent: [8, 9, 10, 11] });
    expect([countRtts(rounds), countLost(rounds)]).toEqual([12, 0]);
    expect(countRtts(runReno({ slots: 12, rwnd: 16 }))).toBe(7);
  });

  it("3 중복 ACK는 cwnd를 절반으로, 타임아웃은 ssthresh를 절반으로 내리고 cwnd를 1로 되돌린다", () => {
    const dropped = renoWith({ 3: "drop" }, 5);
    expect(dropped[3]).toMatchObject({ signal: "dup-ack", lost: [{ seq: 8, why: "drop" }] });
    expect(dropped[4]).toMatchObject({ cwnd: 4, ssthresh: 4, phase: "recovery" });

    const blocked = renoWith({ 3: "block" }, 8);
    expect(blocked[3]).toMatchObject({ signal: "timeout", acks: [] });
    expect(blocked[3]!.lost).toHaveLength(8);
    expect(blocked.slice(4).map(({ cwnd }) => cwnd)).toEqual([1, 2, 4, 5]);
    expect(blocked[4]).toMatchObject({ ssthresh: 4, phase: "slow-start" });
  });

  it("앞 번호를 잃으면 확인받지 못한 범위가 rwnd를 넘지 않게 보낸다", () => {
    const small = { slots: 12, rwnd: 4 };
    const rounds = renoWith({ 3: "drop" }, 6, small);
    expect(rounds[3]).toMatchObject({ sent: [8, 9, 10, 11], signal: "dup-ack" });
    // 9~11이 선반에서 8을 기다리므로 빈칸은 8의 자리뿐이다.
    expect(rounds[4]).toMatchObject({ cwnd: 4, sent: [8], acks: [12] });
    expect(rounds[5]!.sent).toEqual([12, 13, 14, 15]);
  });

  it("하나만 잃어도 뒤따라 도착한 것이 3개가 안 되면 타임아웃이다", () => {
    expect(sendRound([], NARROW, mine(4), "drop").signal).toBe("dup-ack");
    expect(sendRound([], NARROW, mine(3), "drop").signal).toBe("timeout");
  });
});
