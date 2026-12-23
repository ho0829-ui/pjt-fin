/**
 * TCP Reno의 혼잡 제어. RTT 한 번을 한 걸음으로 줄인 모형이다.
 * 한 걸음마다 `min(cwnd, rwnd)`개를 한 묶음으로 보내고, 돌아온 ACK를 보고 다음 `cwnd`를 정한다.
 */
export const TOTAL_PACKETS = 40;
export const INITIAL_SSTHRESH = 8;
/** 직접 조절할 때 고를 수 있는 가장 큰 묶음 */
export const MAX_WINDOW = 16;
const DUP_ACKS = 3;

export interface TcpRoute {
  /** 라우터가 한 묶음에서 받아 줄 수 있는 수 */
  slots: number;
  /** 받는 쪽 버퍼의 빈칸. 앱이 RTT마다 모두 읽어 가서 늘 같은 값을 알려 온다. */
  rwnd: number;
}

export type TcpPhase = "slow-start" | "avoidance" | "recovery";
/** 사용자가 일부러 일으키는 사고 */
export type TcpTrouble = "drop" | "block";

/** 다음 묶음을 정하는 값. 직접 조절할 때는 Reno의 값이 없다. */
export interface TcpWindow {
  cwnd: number;
  ssthresh: number | null;
  phase: TcpPhase | null;
}

export interface TcpLoss {
  seq: number;
  why: "router" | TcpTrouble;
}

export interface TcpRound extends TcpWindow {
  /** 보낸 패킷 번호. 잃은 것을 먼저 다시 보낸다. */
  sent: number[];
  lost: TcpLoss[];
  /** 돌아온 ACK 번호(다음에 받고 싶은 패킷). 도착한 것마다 하나씩 온다. */
  acks: number[];
  signal: "ok" | "dup-ack" | "timeout";
}

export const RENO_START: TcpWindow = {
  cwnd: 1,
  ssthresh: INITIAL_SSTHRESH,
  phase: "slow-start",
};

const arrivedIn = ({ sent, lost }: TcpRound) =>
  sent.filter((seq) => !lost.some((loss) => loss.seq === seq));

/** 아직 도착하지 않은 패킷 번호. 빠른 번호부터다. */
export function pendingPackets(rounds: readonly TcpRound[]): number[] {
  const arrived = new Set(rounds.flatMap(arrivedIn));
  return Array.from({ length: TOTAL_PACKETS }, (_, i) => i + 1).filter((seq) => !arrived.has(seq));
}

/**
 * 라우터 칸을 넘겨 떨어지는 패킷. 조금 넘치면 꽉 찬 순간에 온 것만 떨어지고,
 * 그사이 칸이 비어 뒤따라온 셋은 들어간다. 많이 넘치면 뒤따라온 것까지 모두 떨어진다.
 */
function overflow(seqs: readonly number[], slots: number): number[] {
  const over = seqs.length - slots;
  if (over <= 0) return [];
  const first = over <= DUP_ACKS ? slots - DUP_ACKS : slots;
  return seqs.slice(first, first + over);
}

/** 묶음 하나를 보내고 ACK가 돌아올 때까지. */
export function sendRound(
  rounds: readonly TcpRound[],
  route: TcpRoute,
  window: TcpWindow,
  trouble: TcpTrouble | null = null,
): TcpRound {
  const pending = pendingPackets(rounds);
  // 앞 번호를 잃으면 뒤따라온 것이 선반에서 기다리므로, 그 앞 번호부터 rwnd칸까지만 보낼 수 있다.
  const sent = pending
    .filter((seq) => seq < pending[0]! + route.rwnd)
    .slice(0, Math.min(window.cwnd, route.rwnd));
  const hit = trouble === "block" ? sent : trouble === "drop" ? sent.slice(0, 1) : [];
  const reached = sent.filter((seq) => !hit.includes(seq));
  const spilled = overflow(reached, route.slots);
  const lost: TcpLoss[] = [
    ...hit.map((seq): TcpLoss => ({ seq, why: trouble! })),
    ...spilled.map((seq): TcpLoss => ({ seq, why: "router" })),
  ];
  const arrived = reached.filter((seq) => !spilled.includes(seq));

  const missing = new Set(pending);
  const acks = arrived.map((seq) => {
    missing.delete(seq);
    return missing.values().next().value ?? TOTAL_PACKETS + 1;
  });
  const firstLost = lost.length > 0 ? Math.min(...lost.map(({ seq }) => seq)) : null;
  const behind = firstLost === null ? 0 : arrived.filter((seq) => seq > firstLost).length;
  return {
    ...window,
    sent,
    lost,
    acks,
    signal: firstLost === null ? "ok" : behind >= DUP_ACKS ? "dup-ack" : "timeout",
  };
}

/** Reno가 정하는 다음 `cwnd`. */
export function renoNext({ cwnd, ssthresh, phase, signal }: TcpRound): TcpWindow {
  const half = Math.max(2, Math.floor(cwnd / 2));
  if (signal === "timeout") return { cwnd: 1, ssthresh: half, phase: "slow-start" };
  if (signal === "dup-ack") return { cwnd: half, ssthresh: half, phase: "recovery" };
  const limit = ssthresh ?? INITIAL_SSTHRESH;
  if (phase !== "slow-start") return { cwnd: cwnd + 1, ssthresh: limit, phase: "avoidance" };
  const grown = Math.min(cwnd * 2, limit);
  return { cwnd: grown, ssthresh: limit, phase: grown >= limit ? "avoidance" : "slow-start" };
}

/** 타임아웃은 ACK를 기다리느라 한 번을 더 쓴다. */
export const countRtts = (rounds: readonly TcpRound[]) =>
  rounds.reduce((sum, { signal }) => sum + (signal === "timeout" ? 2 : 1), 0);

export const countLost = (rounds: readonly TcpRound[]) =>
  rounds.reduce((sum, { lost }) => sum + lost.length, 0);

/** 방해 없이 Reno에 끝까지 맡긴 결과 */
export function runReno(route: TcpRoute): TcpRound[] {
  const rounds: TcpRound[] = [];
  while (pendingPackets(rounds).length > 0) {
    const last = rounds.at(-1);
    rounds.push(sendRound(rounds, route, last ? renoNext(last) : RENO_START));
  }
  return rounds;
}
