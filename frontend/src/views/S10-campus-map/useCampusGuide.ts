import { computed, onBeforeUnmount, type Ref, ref, watch } from "vue";

import { getBuilding } from "@/api/buildings";
import type { CampusMapBuilding } from "@/api/campus";
import { getMyProgress, type MyProgressItem } from "@/api/experiments";
import { getRecommendations, type RecommendationItem } from "@/api/recommendations";
import type { useAuthStore } from "@/stores/auth";
import { useInterestsStore } from "@/stores/interests";

import { type LabExperiments, type LabSummary, pickGuide, summarizeLab } from "./campusGuide";

/**
 * 연구동별 실험 수·내 진행도와 "다음에 할 일"을 모은다.
 * 부가 정보이므로 일부 요청이 실패하면 그 부분만 빠지고 지도는 그대로 쓴다.
 */
export function useCampusGuide(
  buildings: Ref<readonly CampusMapBuilding[]>,
  auth: ReturnType<typeof useAuthStore>,
) {
  const interests = useInterestsStore();
  const labs = ref<LabExperiments[]>([]);
  const progress = ref<MyProgressItem[] | null>(null);
  const recommendation = ref<RecommendationItem | null>(null);
  /** 목록·진행도·추천을 모두 확인한 뒤에만 권한다(안내가 바뀌며 깜빡이지 않게). */
  const progressSettled = ref(false);
  let labSeq = 0;
  let progressSeq = 0;

  async function loadLabs(items: readonly CampusMapBuilding[]): Promise<void> {
    const seq = ++labSeq;
    const open = items.filter((item) => item.kind === "lab" && item.status === "open");
    const results = await Promise.allSettled(open.map((item) => getBuilding(item.slug)));
    if (seq !== labSeq) return;
    labs.value = results.flatMap((result) =>
      result.status === "fulfilled" && result.value.experiments?.length
        ? [
            {
              slug: result.value.slug,
              name: result.value.name,
              experiments: result.value.experiments,
            },
          ]
        : [],
    );
  }

  async function loadProgress(isAuthenticated: boolean): Promise<void> {
    const seq = ++progressSeq;
    progressSettled.value = false;
    let items: MyProgressItem[] | null = null;
    let picked: RecommendationItem | null = null;
    if (isAuthenticated) {
      try {
        items = (await getMyProgress()) ?? null;
      } catch {
        items = null;
      }
      if (seq !== progressSeq) return;
      // 하던 실험이 있으면 그것을 권하므로, 보여 주지 않을 추천은 요청하지 않는다(노출이 기록된다).
      if (!items?.some((item) => item.status === "in_progress")) {
        try {
          picked = (await getRecommendations({ context: "home", limit: 1 }))[0] ?? null;
        } catch {
          picked = null;
        }
      }
    }
    if (seq !== progressSeq) return;
    progress.value = items;
    recommendation.value = picked;
    progressSettled.value = true;
  }

  /**
   * 관심사를 바꾼 뒤 추천만 다시 읽는다. 하던 실험이 있으면 추천을 보여 주지 않으므로 요청하지 않는다.
   * 새 추천이 올 때까지(실패하면 그대로) 지금 안내를 남겨 깜빡이지 않게 한다.
   */
  async function refreshRecommendation(): Promise<void> {
    if (!auth.initialized || !auth.isAuthenticated) return;
    if (!progressSettled.value) {
      // 아직 읽는 중이면 바꾸기 전 관심사로 받은 추천일 수 있어 처음부터 다시 읽는다.
      void loadProgress(true);
      return;
    }
    if (progress.value?.some((item) => item.status === "in_progress")) return;
    const seq = ++progressSeq;
    try {
      const [picked] = await getRecommendations({ context: "home", limit: 1 });
      if (seq === progressSeq) recommendation.value = picked ?? null;
    } catch {
      // 부가 정보라 지금 안내를 그대로 둔다.
    }
  }

  watch(buildings, (items) => void loadLabs(items));
  watch(
    () => interests.savedCount,
    () => void refreshRecommendation(),
  );
  watch(
    [() => auth.initialized, () => auth.isAuthenticated],
    ([initialized, isAuthenticated]) => {
      if (initialized) void loadProgress(isAuthenticated);
    },
    { immediate: true },
  );
  onBeforeUnmount(() => {
    labSeq += 1;
    progressSeq += 1;
  });

  const labSummaries = computed<Record<string, LabSummary>>(() =>
    Object.fromEntries(labs.value.map((lab) => [lab.slug, summarizeLab(lab, progress.value)])),
  );
  const guide = computed(() =>
    progressSettled.value ? pickGuide(labs.value, progress.value, recommendation.value) : null,
  );

  return { labSummaries, guide };
}
