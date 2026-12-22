import { onBeforeUnmount, onMounted, ref } from "vue";

import { listAdvisorAssignments, type AdvisorAssignmentItem } from "@/api/advisor";
import { getExperimentProgress } from "@/api/experiments";
import {
  useExperimentHandoffStore,
  type ExperimentResultHandoff,
} from "@/stores/experimentHandoff";

import { ASSIGNMENTS_PAGE_SIZE } from "./assignmentHelpers";

export const WAIT_POLL_MS = 3_000;
export const WAIT_LIMIT_MS = 30_000;
/** 이보다 오래된 풀이면 과제 만들기는 이미 끝났다고 본다(재시도까지 해도 30초 안팎이다). */
const JUST_NOW_MS = 60_000;

/** 이미 기다려 본 풀이. 과제함을 다시 열어도 같은 풀이로 또 기다리지 않는다. */
const settledResults = new WeakSet<ExperimentResultHandoff>();

/**
 * 방금 틀린 문제의 과제가 만들어지는 동안 과제함을 저절로 갱신한다.
 *
 * 채점 응답에는 과제가 생길지가 없으므로(중복·하루 한도·장애면 안 생긴다) 새 과제가 보이거나
 * 30초가 지나면 멈춘다. 방금 틀린 문제가 없으면 요청을 하나도 더 보내지 않는다.
 */
export function useNewAssignmentWait(onArrived: (items: AdvisorAssignmentItem[]) => void) {
  const handoff = useExperimentHandoffStore();
  const waiting = ref(false);

  let seq = 0;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let abort: AbortController | null = null;
  let deadline = 0;
  let current: ExperimentResultHandoff | null = null;
  let knownIds: ReadonlySet<number> = new Set();

  function pause(): void {
    seq += 1;
    if (timer !== null) clearTimeout(timer);
    timer = null;
    abort?.abort();
    abort = null;
  }

  function stop(): void {
    pause();
    waiting.value = false;
  }

  function settle(): void {
    if (current) settledResults.add(current);
    stop();
  }

  /** 진행 중 목록을 막 읽은 뒤에 부른다. */
  async function start(loaded: readonly AdvisorAssignmentItem[]): Promise<void> {
    stop();
    const result = handoff.result;
    const wrongCount = result?.attempts.filter((attempt) => !attempt.is_correct).length ?? 0;
    if (!result || wrongCount === 0 || settledResults.has(result)) return;

    const mySeq = seq;
    let gradedAt: number;
    try {
      gradedAt = Date.parse((await getExperimentProgress(result.experimentSlug)).updated_at ?? "");
    } catch {
      return;
    }
    if (mySeq !== seq) return;
    current = result;
    const arrived = loaded.filter(
      (item) =>
        item.experiment_slug === result.experimentSlug &&
        Date.parse(item.created_at) >= gradedAt - JUST_NOW_MS,
    );
    if (!(Date.now() - gradedAt < JUST_NOW_MS) || arrived.length >= wrongCount) {
      settle();
      return;
    }
    knownIds = new Set(loaded.map((item) => item.id));
    deadline = Date.now() + WAIT_LIMIT_MS;
    waiting.value = true;
    schedule();
  }

  function schedule(): void {
    if (document.visibilityState === "hidden") return;
    timer = setTimeout(() => void poll(), WAIT_POLL_MS);
  }

  async function poll(): Promise<void> {
    pause();
    const mySeq = seq;
    abort = new AbortController();
    try {
      const page = await listAdvisorAssignments(
        { status: "assigned", limit: ASSIGNMENTS_PAGE_SIZE },
        abort.signal,
      );
      if (mySeq !== seq) return;
      const arrived = page.assignments.filter((item) => !knownIds.has(item.id));
      if (arrived.length > 0) {
        settle();
        onArrived(arrived);
        return;
      }
    } catch {
      // 잠깐의 실패는 다음 차례에 다시 읽는다.
      if (mySeq !== seq) return;
    }
    if (Date.now() >= deadline) settle();
    else schedule();
  }

  function onVisibilityChange(): void {
    if (!waiting.value) return;
    if (document.visibilityState === "hidden") pause();
    else void poll();
  }

  onMounted(() => document.addEventListener("visibilitychange", onVisibilityChange));
  onBeforeUnmount(() => {
    stop();
    document.removeEventListener("visibilitychange", onVisibilityChange);
  });

  return { waiting, start, stop };
}
