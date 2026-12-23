/** 페이지 교체. 참조열과 프레임 수만으로 매 요청의 결과를 미리 계산한다. */
export type PagingPolicy = "FIFO" | "LRU" | "OPT";
export const PAGING_POLICIES: readonly PagingPolicy[] = ["FIFO", "LRU", "OPT"];

export interface PagingStep {
  page: number;
  hit: boolean;
  /** 페이지가 놓인(또는 이미 있던) 자리 */
  slot: number;
  /** 자리를 내준 페이지. 빈자리에 놓았거나 이미 있었으면 null */
  evicted: number | null;
  /** 이 요청을 처리한 뒤의 자리들 */
  frames: (number | null)[];
}

/** 자리가 꽉 찼을 때 비울 자리를 고른다. */
export function chooseVictim(
  policy: PagingPolicy,
  refs: readonly number[],
  at: number,
  history: readonly PagingStep[],
): number {
  const frames = history[history.length - 1]!.frames;
  const score = frames.map((page) => {
    if (policy === "FIFO") {
      // 가장 최근에 들어온 시각
      return history.map((step) => (step.hit ? null : step.page)).lastIndexOf(page);
    }
    if (policy === "LRU") return refs.lastIndexOf(page!, at - 1);
    const next = refs.indexOf(page!, at);
    // 앞으로 가장 늦게(또는 영영) 쓰이지 않을 페이지가 가장 작은 값이 되게 뒤집는다.
    return next === -1 ? -Infinity : -next;
  });
  return score.indexOf(Math.min(...score));
}

/** 요청 하나를 처리한다. 자리가 꽉 찬 폴트인데 victim을 주지 않으면 null */
export function requestPage(
  previous: readonly (number | null)[],
  page: number,
  victim: number | null,
): PagingStep | null {
  const frames = [...previous];
  const found = frames.indexOf(page);
  if (found >= 0) return { page, hit: true, slot: found, evicted: null, frames };
  const empty = frames.indexOf(null);
  const slot = empty >= 0 ? empty : victim;
  if (slot === null) return null;
  const evicted = frames[slot] ?? null;
  frames[slot] = page;
  return { page, hit: false, slot, evicted, frames };
}

export function runPaging(
  refs: readonly number[],
  frameCount: number,
  policy: PagingPolicy,
): PagingStep[] {
  const steps: PagingStep[] = [];
  refs.forEach((page, at) => {
    const previous = steps[at - 1]?.frames ?? Array<number | null>(frameCount).fill(null);
    const full = !previous.includes(null) && !previous.includes(page);
    const victim = full ? chooseVictim(policy, refs, at, steps) : null;
    steps.push(requestPage(previous, page, victim)!);
  });
  return steps;
}

export const countFaults = (steps: readonly PagingStep[]) =>
  steps.filter((step) => !step.hit).length;
