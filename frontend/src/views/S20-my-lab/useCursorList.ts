import { onBeforeUnmount, ref, type Ref } from "vue";

import { normalizeApiError, type ApiError } from "@/api/errors";
import type { CursorPage } from "@/api/myLab";

export interface CursorList<T> {
  items: Ref<T[]>;
  nextCursor: Ref<string | null>;
  loading: Ref<boolean>;
  error: Ref<ApiError | null>;
  loadingMore: Ref<boolean>;
  moreError: Ref<ApiError | null>;
  reload: () => Promise<void>;
  loadMore: () => Promise<void>;
}

/**
 * 탭 하나의 커서 목록 상태(로딩·에러·더 보기).
 * 탭마다 따로 만들어 한 탭의 실패가 다른 탭에 번지지 않게 한다.
 */
export function useCursorList<T>(
  fetchPage: (cursor: string | null) => Promise<CursorPage<T>>,
  keyOf: (item: T) => string | number,
): CursorList<T> {
  const items = ref<T[]>([]) as Ref<T[]>;
  const nextCursor = ref<string | null>(null);
  const loading = ref(true);
  const error = ref<ApiError | null>(null);
  const loadingMore = ref(false);
  const moreError = ref<ApiError | null>(null);
  let seq = 0;

  async function reload(): Promise<void> {
    const mySeq = ++seq;
    loading.value = true;
    error.value = null;
    moreError.value = null;
    try {
      const page = await fetchPage(null);
      if (mySeq !== seq) return;
      items.value = page.items;
      nextCursor.value = page.nextCursor;
    } catch (err) {
      if (mySeq !== seq) return;
      items.value = [];
      nextCursor.value = null;
      error.value = normalizeApiError(err);
    } finally {
      if (mySeq === seq) loading.value = false;
    }
  }

  async function loadMore(): Promise<void> {
    if (!nextCursor.value || loadingMore.value) return;
    const mySeq = seq;
    loadingMore.value = true;
    moreError.value = null;
    try {
      const page = await fetchPage(nextCursor.value);
      if (mySeq !== seq) return;
      const seen = new Set(items.value.map(keyOf));
      items.value = [...items.value, ...page.items.filter((it) => !seen.has(keyOf(it)))];
      nextCursor.value = page.nextCursor;
    } catch (err) {
      if (mySeq !== seq) return;
      moreError.value = normalizeApiError(err);
    } finally {
      loadingMore.value = false;
    }
  }

  onBeforeUnmount(() => {
    seq += 1;
  });

  return { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore };
}
