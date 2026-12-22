import { computed, onBeforeUnmount, type Ref, ref, watch } from "vue";

import { getBuilding } from "@/api/buildings";
import type { CampusMapBuilding } from "@/api/campus";
import { getMyProgress, type MyProgressItem } from "@/api/experiments";
import type { useAuthStore } from "@/stores/auth";

import { type LabExperiments, type LabSummary, pickGuide, summarizeLab } from "./campusGuide";

/**
 * 연구동별 실험 수·내 진행도와 "다음에 할 일"을 모은다.
 * 부가 정보이므로 일부 요청이 실패하면 그 부분만 빠지고 지도는 그대로 쓴다.
 */
export function useCampusGuide(
  buildings: Ref<readonly CampusMapBuilding[]>,
  auth: ReturnType<typeof useAuthStore>,
) {
  const labs = ref<LabExperiments[]>([]);
  const progress = ref<MyProgressItem[] | null>(null);
  /** 목록과 진행도를 모두 확인한 뒤에만 권한다(안내가 바뀌며 깜빡이지 않게). */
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
    if (isAuthenticated) {
      try {
        items = (await getMyProgress()) ?? null;
      } catch {
        items = null;
      }
    }
    if (seq !== progressSeq) return;
    progress.value = items;
    progressSettled.value = true;
  }

  watch(buildings, (items) => void loadLabs(items));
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
    progressSettled.value ? pickGuide(labs.value, progress.value) : null,
  );

  return { labSummaries, guide };
}
