<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, RouterLink, useRouter } from "vue-router";

import { createGbEvent, getGbQuestionPool, type GbPoolQuestion } from "@/api/admin";
import { fieldErrors, normalizeApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import LoadMore from "@/views/S20-my-lab/LoadMore.vue";
import { useCursorList } from "@/views/S20-my-lab/useCursorList";

import { describeAdminError } from "./adminErrors";
import {
  GB_QUESTIONS_MAX,
  GB_TIME_LIMIT,
  GB_TITLE_MAX_LENGTH,
  kstInputToIso,
  LAB_FILTERS,
  labLabel,
} from "./gbEvent";

type FieldKey = "title" | "scheduled_at" | "time_limit_sec" | "question_ids";

const router = useRouter();

const title = ref("");
const scheduledAt = ref("");
const timeLimit = ref<number | "">(GB_TIME_LIMIT.default);
/** 고른 순서가 출제 순서다. */
const picked = ref<GbPoolQuestion[]>([]);
const building = ref<string | null>(null);

const errors = ref<Partial<Record<FieldKey, string>>>({});
const formError = ref<string | null>(null);
const saving = ref(false);
let saved = false;
let disposed = false;

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<GbPoolQuestion>(
    (cursor) => getGbQuestionPool({ building: building.value, cursor }),
    (question) => question.question_id ?? question.body,
  );
watch(building, () => void reload(), { immediate: true });

const pickedIds = computed(() => picked.value.map((q) => q.question_id));
const full = computed(() => picked.value.length >= GB_QUESTIONS_MAX);

function orderOf(question: GbPoolQuestion): number {
  return pickedIds.value.indexOf(question.question_id) + 1;
}

function toggle(question: GbPoolQuestion): void {
  if (question.question_id === null) return;
  if (orderOf(question) > 0) {
    picked.value = picked.value.filter((q) => q.question_id !== question.question_id);
  } else if (!full.value) {
    picked.value = [...picked.value, question];
  }
}

/** 고친 칸의 오류는 바로 지운다. */
function clearErrorOn(source: () => unknown, key: FieldKey): void {
  watch(source, () => {
    if (errors.value[key]) errors.value = { ...errors.value, [key]: undefined };
  });
}
clearErrorOn(() => title.value, "title");
clearErrorOn(() => scheduledAt.value, "scheduled_at");
clearErrorOn(() => timeLimit.value, "time_limit_sec");
clearErrorOn(() => picked.value, "question_ids");

function validate(): string | null {
  const next: Partial<Record<FieldKey, string>> = {};
  if (!title.value.trim()) next.title = "제목을 입력해 주세요.";
  const iso = kstInputToIso(scheduledAt.value);
  if (!iso) next.scheduled_at = "시작 시각을 골라 주세요.";
  else if (Date.parse(iso) <= Date.now()) next.scheduled_at = "지금보다 뒤의 시각을 골라 주세요.";
  const limit = timeLimit.value;
  if (
    typeof limit !== "number" ||
    !Number.isInteger(limit) ||
    limit < GB_TIME_LIMIT.min ||
    limit > GB_TIME_LIMIT.max
  ) {
    next.time_limit_sec = `${GB_TIME_LIMIT.min}초에서 ${GB_TIME_LIMIT.max}초 사이로 적어 주세요.`;
  }
  if (picked.value.length === 0) next.question_ids = "문제를 하나 이상 골라 주세요.";
  errors.value = next;
  return Object.keys(next).length === 0 ? iso : null;
}

const FIELD_IDS: Record<FieldKey, string> = {
  title: "a1-title",
  scheduled_at: "a1-scheduled-at",
  time_limit_sec: "a1-time-limit",
  question_ids: "a1-questions",
};

async function focusFirstError(): Promise<void> {
  await nextTick();
  const first = (Object.keys(FIELD_IDS) as FieldKey[]).find((key) => errors.value[key]);
  if (first) document.getElementById(FIELD_IDS[first])?.focus();
}

async function submit(): Promise<void> {
  if (saving.value) return;
  formError.value = null;
  const iso = validate();
  if (!iso) {
    void focusFirstError();
    return;
  }
  saving.value = true;
  try {
    const event = await createGbEvent({
      title: title.value.trim(),
      scheduled_at: iso,
      time_limit_sec: Number(timeLimit.value),
      question_ids: pickedIds.value.filter((id): id is number => id !== null),
    });
    if (disposed) return;
    saved = true;
    await router.replace({ query: { event: String(event.id) } });
  } catch (err: unknown) {
    if (disposed) return;
    const apiError = normalizeApiError(err);
    const next: Partial<Record<FieldKey, string>> = {};
    if (apiError.code === "VALIDATION_FAILED") {
      for (const [key, messages] of Object.entries(fieldErrors(apiError))) {
        const field = key.split(".")[0] as FieldKey;
        if (Object.hasOwn(FIELD_IDS, field)) next[field] ??= messages[0];
      }
    }
    errors.value = next;
    if (Object.keys(next).length > 0) void focusFirstError();
    else formError.value = describeAdminError(apiError);
  } finally {
    saving.value = false;
  }
}

function confirmLeave(): boolean {
  const dirty = title.value.trim() !== "" || scheduledAt.value !== "" || picked.value.length > 0;
  if (saved || !dirty) return true;
  return window.confirm("만들던 회차가 사라져요. 이 화면을 떠날까요?");
}
onBeforeRouteLeave(confirmLeave);
onBeforeRouteUpdate(confirmLeave);

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <form class="d-flex flex-column gap-3" novalidate @submit.prevent="submit">
    <RouterLink
      to="/admin/golden-bell"
      class="btn btn-outline-light btn-sm align-self-start"
      data-testid="a1-back"
    >
      ← 회차 목록
    </RouterLink>

    <Panel as="section" aria-labelledby="a1-form-title">
      <h3 id="a1-form-title" class="section-title mb-3">새 회차 만들기</h3>
      <div class="form-grid">
        <div class="form-grid__wide">
          <label for="a1-title" class="form-label fw-bold text-ink-strong">제목</label>
          <input
            id="a1-title"
            v-model="title"
            type="text"
            class="form-control"
            :class="{ 'is-invalid': errors.title }"
            :maxlength="GB_TITLE_MAX_LENGTH"
            :aria-describedby="errors.title ? 'a1-title-error' : undefined"
          />
          <p v-if="errors.title" id="a1-title-error" class="invalid-feedback mb-0">
            {{ errors.title }}
          </p>
        </div>
        <div>
          <label for="a1-scheduled-at" class="form-label fw-bold text-ink-strong">
            시작 시각 (한국 시각)
          </label>
          <input
            id="a1-scheduled-at"
            v-model="scheduledAt"
            type="datetime-local"
            class="form-control"
            :class="{ 'is-invalid': errors.scheduled_at }"
            :aria-describedby="errors.scheduled_at ? 'a1-scheduled-at-error' : undefined"
          />
          <p v-if="errors.scheduled_at" id="a1-scheduled-at-error" class="invalid-feedback mb-0">
            {{ errors.scheduled_at }}
          </p>
        </div>
        <div>
          <label for="a1-time-limit" class="form-label fw-bold text-ink-strong">
            한 문제 제한 시간 (초)
          </label>
          <input
            id="a1-time-limit"
            v-model.number="timeLimit"
            type="number"
            inputmode="numeric"
            class="form-control"
            :class="{ 'is-invalid': errors.time_limit_sec }"
            :min="GB_TIME_LIMIT.min"
            :max="GB_TIME_LIMIT.max"
            :aria-describedby="errors.time_limit_sec ? 'a1-time-limit-error' : undefined"
          />
          <p v-if="errors.time_limit_sec" id="a1-time-limit-error" class="invalid-feedback mb-0">
            {{ errors.time_limit_sec }}
          </p>
        </div>
      </div>
    </Panel>

    <Panel as="section" aria-labelledby="a1-questions">
      <div class="d-flex flex-wrap align-items-baseline justify-content-between gap-2 mb-1">
        <h3 id="a1-questions" class="section-title" tabindex="-1">문제 고르기</h3>
        <span class="fw-bold text-ink-strong" aria-live="polite" data-testid="a1-picked-count">
          {{ picked.length }} / {{ GB_QUESTIONS_MAX }}개
        </span>
      </div>
      <p class="text-ink-muted mb-3">고른 순서대로 나와요.</p>
      <p
        v-if="errors.question_ids"
        class="invalid-feedback d-block"
        role="alert"
        data-testid="a1-questions-error"
      >
        {{ errors.question_ids }}
      </p>
      <div class="segment mb-3" role="group" aria-label="연구동 필터">
        <button
          type="button"
          :class="building === null ? 'is-active' : ''"
          :aria-pressed="building === null"
          @click="building = null"
        >
          전체
        </button>
        <button
          v-for="lab in LAB_FILTERS"
          :key="lab.slug"
          type="button"
          :class="building === lab.slug ? 'is-active' : ''"
          :aria-pressed="building === lab.slug"
          :data-testid="`a1-filter-${lab.slug}`"
          @click="building = lab.slug"
        >
          {{ lab.label }}
        </button>
      </div>

      <LoadingState v-if="loading" label="문제를 불러오는 중…" variant="skeleton" />
      <ErrorState
        v-else-if="error"
        :error="error"
        title="문제를 불러오지 못했어요"
        @retry="reload"
      />
      <EmptyState
        v-else-if="items.length === 0"
        title="낼 수 있는 문제가 없어요"
        description="골든벨용으로 표시한 퀴즈만 나와요."
      />
      <template v-else>
        <ul class="list-unstyled d-flex flex-column gap-2 mb-0">
          <li v-for="question in items" :key="question.question_id ?? question.body">
            <button
              type="button"
              class="pool-item px-3 py-3"
              :class="orderOf(question) ? 'tint-box' : 'soft-box'"
              :aria-pressed="orderOf(question) > 0"
              :disabled="full && !orderOf(question)"
              :data-testid="`a1-pool-${question.question_id}`"
              @click="toggle(question)"
            >
              <span class="pool-item__order" :class="{ 'is-picked': orderOf(question) }">
                {{ orderOf(question) || "+" }}
              </span>
              <span class="feed__text">
                <span class="fw-bold text-ink-strong">{{ question.body }}</span>
                <span class="small text-ink-muted">
                  {{ labLabel(question.building_slug) }} · {{ question.experiment_title }}
                </span>
                <span class="small">정답: {{ question.choices[question.answer] }}</span>
              </span>
            </button>
          </li>
        </ul>
        <LoadMore
          :has-more="nextCursor !== null"
          :loading="loadingMore"
          :error="moreError"
          testid="a1-pool"
          @more="loadMore"
        />
      </template>
    </Panel>

    <p v-if="formError" class="text-danger mb-0" role="alert" data-testid="a1-form-error">
      {{ formError }}
    </p>
    <button
      type="submit"
      class="btn btn-light align-self-start px-4"
      :disabled="saving"
      data-testid="a1-submit"
    >
      {{ saving ? "만드는 중…" : "회차 만들기" }}
    </button>
  </form>
</template>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
  gap: 1rem;
}

.form-grid__wide {
  grid-column: 1 / -1;
}

.pool-item {
  display: flex;
  gap: 0.875rem;
  align-items: flex-start;
  width: 100%;
  color: var(--color-ink);
  text-align: left;
  border: 0;
}

.pool-item:disabled {
  opacity: 0.55;
}

.pool-item__order {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  color: var(--color-ink-muted);
  font-weight: 700;
  background-color: var(--fill);
  border-radius: 50%;
}

.pool-item__order.is-picked {
  color: var(--color-on-accent);
  background-color: var(--accent);
}
</style>
