<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { onBeforeRouteLeave, RouterLink, useRoute, useRouter } from "vue-router";

import { fieldErrors, normalizeApiError, type ApiError } from "@/api/errors";
import {
  createPost,
  getPost,
  POST_CATEGORY_LABELS,
  updatePost,
  WRITABLE_CATEGORIES,
  type PostCategory,
  type PostDetail,
  type PostUpdateRequest,
} from "@/api/lounge";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { isStateWithinByteLimit } from "@/simulators/simulatorState";
import { SIMULATOR_STATE_MAX_BYTES } from "@/simulators/types";
import { useAuthStore } from "@/stores/auth";
import { useExperimentHandoffStore } from "@/stores/experimentHandoff";

import LoungeAuthNotice from "../S22-lounge/LoungeAuthNotice.vue";
import {
  ATTACHED_EXPERIMENT_SLUG_KEY,
  describeWriteError,
  firstQueryValue,
  isExperimentSlug,
  parsePostId,
  POST_BODY_MAX_LENGTH,
  POST_TITLE_MAX_LENGTH,
} from "../S22-lounge/loungeFormat";
import PostCategoryBadge from "../S22-lounge/PostCategoryBadge.vue";
import SimulatorStatePreview from "../S22-lounge/SimulatorStatePreview.vue";

type FieldKey = "category" | "title" | "body" | "simulator_state";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const handoffStore = useExperimentHandoffStore();

const isEdit = computed(() => route.name === "S27-edit");
const editPostId = computed(() => (isEdit.value ? parsePostId(route.params.id) : null));

const loading = ref(true);
const notFound = ref(false);
const forbidden = ref(false);
const loadError = ref<ApiError | null>(null);

const original = ref<PostDetail | null>(null);
const category = ref<PostCategory>("question");
const title = ref("");
const body = ref("");
const showPreview = ref(false);

/** 보낼 시뮬레이터 상태. 작성: S13 첨부, 수정: 기존 첨부 */
const attachment = ref<Record<string, unknown> | null>(null);
const attachmentRemoved = ref(false);
/** S13에서 왔지만 첨부할 상태가 없을 때 안내용 */
const handoffSlugWithoutState = ref<string | null>(null);

const submitting = ref(false);
const submitted = ref(false);
const errors = ref<Partial<Record<FieldKey, string>>>({});
const formError = ref<string | null>(null);

let loadSeq = 0;
let disposed = false;
let initialSnapshot = "";
/**
 * 폼을 실제로 보여 줄 때만 true다. 로그인·인증 안내, 403·404, 불러오기 오류처럼
 * 폼이 없는 상태에서는 떠날 때 확인을 띄우지 않는다.
 */
const formReady = ref(false);

const titleInput = ref<HTMLInputElement | null>(null);
const bodyInput = ref<HTMLTextAreaElement | null>(null);

const canWrite = computed(() => authStore.isAuthenticated && authStore.me?.email_verified === true);
const isConferencePost = computed(() => original.value?.category === "conference");
const pageTitle = computed(() => (isEdit.value ? "글 수정" : "글쓰기"));
/**
 * 새 글 첨부는 S13 상태에 실험 slug를 더해 보내므로 4KB 경계를 넘을 수 있다. 보내기 전에 알린다.
 * 수정 모드의 기존 첨부는 서버가 이미 받은 값이고 다시 보내지 않으므로 검사하지 않는다.
 */
const attachmentTooLarge = computed(
  () => !isEdit.value && attachment.value !== null && !isStateWithinByteLimit(attachment.value),
);
const ATTACHMENT_TOO_LARGE_MESSAGE = `첨부한 시뮬레이터 상태가 ${SIMULATOR_STATE_MAX_BYTES}바이트를 넘어요. '첨부 빼기'를 누른 뒤 올려 주세요.`;

function snapshot(): string {
  return JSON.stringify([category.value, title.value, body.value, attachment.value !== null]);
}

const dirty = computed(
  () => formReady.value && !submitted.value && !loading.value && snapshot() !== initialSnapshot,
);

/** 지금 값을 "바뀌지 않은" 기준으로 삼고 폼을 보여 줄 준비가 됐다고 표시한다. */
function markFormReady(): void {
  initialSnapshot = snapshot();
  formReady.value = true;
}

function resetForm(): void {
  formReady.value = false;
  initialSnapshot = "";
  original.value = null;
  category.value = "question";
  title.value = "";
  body.value = "";
  showPreview.value = false;
  attachment.value = null;
  attachmentRemoved.value = false;
  handoffSlugWithoutState.value = null;
  errors.value = {};
  formError.value = null;
  submitted.value = false;
  notFound.value = false;
  forbidden.value = false;
  loadError.value = null;
}

function loadHandoffAttachment(): void {
  const querySlug = firstQueryValue(route.query.experiment);
  const handoff = handoffStore.take();
  if (!handoff || !isExperimentSlug(handoff.experimentSlug)) return;
  // S13은 항상 `?experiment=<slug>`로 보낸다. 쿼리가 없거나 다르면 남은 첨부로 보고 버린다.
  if (querySlug !== handoff.experimentSlug) return;

  // take()가 저장소를 비우므로, 보내거나 빼기 전까지 새로고침해도 남도록 다시 맡겨 둔다.
  handoffStore.setQuestionAttachment(handoff);
  if (handoff.simulatorState) {
    attachment.value = {
      ...(handoff.simulatorState as unknown as Record<string, unknown>),
      [ATTACHED_EXPERIMENT_SLUG_KEY]: handoff.experimentSlug,
    };
  } else {
    handoffSlugWithoutState.value = handoff.experimentSlug;
  }
}

async function loadForm(): Promise<void> {
  const mySeq = ++loadSeq;
  loading.value = true;
  resetForm();

  await authStore.ready;
  if (disposed || mySeq !== loadSeq) return;

  if (!canWrite.value) {
    loading.value = false;
    return;
  }

  if (!isEdit.value) {
    loadHandoffAttachment();
    markFormReady();
    loading.value = false;
    return;
  }

  const id = editPostId.value;
  if (id === null) {
    notFound.value = true;
    loading.value = false;
    return;
  }
  try {
    const detail = await getPost(id);
    if (disposed || mySeq !== loadSeq) return;
    if (!detail.is_mine) {
      forbidden.value = true;
      return;
    }
    original.value = detail;
    category.value = detail.category;
    title.value = detail.title;
    body.value = detail.body;
    const state = detail.simulator_state;
    attachment.value =
      typeof state === "object" && state !== null && !Array.isArray(state)
        ? (state as Record<string, unknown>)
        : null;
    markFormReady();
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 404) notFound.value = true;
    else loadError.value = apiError;
  } finally {
    if (!disposed && mySeq === loadSeq) loading.value = false;
  }
}

function removeAttachment(): void {
  attachment.value = null;
  attachmentRemoved.value = true;
  if (errors.value.simulator_state) errors.value = { ...errors.value, simulator_state: undefined };
  if (!isEdit.value) handoffStore.take();
}

function validateLocally(): boolean {
  const next: Partial<Record<FieldKey, string>> = {};
  if (!title.value.trim()) next.title = "제목을 입력해 주세요.";
  if (!body.value.trim()) next.body = "본문을 입력해 주세요.";
  if (attachmentTooLarge.value) next.simulator_state = ATTACHMENT_TOO_LARGE_MESSAGE;
  errors.value = next;
  return Object.keys(next).length === 0;
}

/** 검증에 실패하면 첫 오류 칸으로 포커스를 옮긴다(화면 위에서 아래 순서). */
async function focusFirstError(): Promise<void> {
  if (!errors.value.title && errors.value.body) showPreview.value = false;
  await nextTick();
  if (errors.value.title) titleInput.value?.focus();
  else if (errors.value.body) bodyInput.value?.focus();
}

function applySubmitError(err: unknown): void {
  const apiError = normalizeApiError(err);
  if (apiError.code === "VALIDATION_FAILED") {
    const byField = fieldErrors(apiError);
    const next: Partial<Record<FieldKey, string>> = {};
    const rest: string[] = [];
    for (const [key, messages] of Object.entries(byField)) {
      const root = key.split(".")[0] as FieldKey;
      if (
        root === "category" ||
        root === "title" ||
        root === "body" ||
        root === "simulator_state"
      ) {
        next[root] = next[root] ?? messages[0];
      } else {
        rest.push(...messages);
      }
    }
    errors.value = next;
    formError.value =
      rest[0] ??
      (Object.keys(next).length === 0 ? apiError.message : "입력한 내용을 확인해 주세요.");
    void focusFirstError();
    return;
  }
  if (apiError.code === "FORBIDDEN") {
    formError.value = isEdit.value ? "작성자만 이 글을 수정할 수 있어요." : apiError.message;
    return;
  }
  if (apiError.status === 409) {
    formError.value = apiError.message;
    return;
  }
  formError.value = describeWriteError(apiError);
}

async function submit(): Promise<void> {
  if (submitting.value || !canWrite.value) return;
  formError.value = null;
  if (!validateLocally()) {
    void focusFirstError();
    return;
  }

  submitting.value = true;
  try {
    let saved: PostDetail;
    if (isEdit.value && original.value) {
      const payload: PostUpdateRequest = { title: title.value, body: body.value };
      if (!isConferencePost.value && category.value !== original.value.category) {
        payload.category = category.value;
      }
      if (attachmentRemoved.value && original.value.simulator_state != null) {
        payload.simulator_state = null;
      }
      saved = await updatePost(original.value.id, payload);
    } else {
      saved = await createPost({
        category: category.value,
        title: title.value,
        body: body.value,
        simulator_state: attachment.value,
      });
      // 보낸 첨부는 비운다(다시 글쓰기에 들어와도 남지 않게).
      handoffStore.take();
    }
    submitted.value = true;
    void router.push(`/lounge/posts/${saved.id}`);
  } catch (err: unknown) {
    applySubmitError(err);
  } finally {
    submitting.value = false;
  }
}

const cancelTarget = computed(() =>
  isEdit.value && editPostId.value !== null ? `/lounge/posts/${editPostId.value}` : "/lounge",
);

onBeforeRouteLeave(() => {
  if (!dirty.value) return true;
  return window.confirm("작성 중인 내용이 사라져요. 이 화면을 떠날까요?");
});

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return;
  event.preventDefault();
  event.returnValue = "";
}

if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", onBeforeUnload);
}

watch(
  () => [isEdit.value, editPostId.value] as const,
  () => {
    void loadForm();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  disposed = true;
  if (typeof window !== "undefined") {
    window.removeEventListener("beforeunload", onBeforeUnload);
  }
});
</script>

<template>
  <div class="lounge-page min-vh-100 py-4" data-testid="view-s27">
    <div class="container-lg d-flex flex-column gap-4">
      <header class="d-flex flex-wrap align-items-center gap-3">
        <RouterLink
          :to="cancelTarget"
          class="btn btn-outline-light btn-sm touch-btn"
          data-testid="s27-back"
        >
          ← {{ isEdit ? "글로" : "라운지" }}
        </RouterLink>
        <h1 class="h3 mb-0 text-ink-strong">{{ pageTitle }}</h1>
      </header>

      <Panel v-if="loading" data-testid="s27-loading">
        <LoadingState :label="isEdit ? '글을 불러오는 중…' : '글쓰기를 준비하는 중…'" />
      </Panel>

      <Panel v-else-if="!authStore.isAuthenticated" data-testid="s27-login-required">
        <LoungeAuthNotice
          reason="login"
          :message="isEdit ? '글을 수정하려면 로그인해 주세요.' : '글을 쓰려면 로그인해 주세요.'"
        />
      </Panel>

      <Panel v-else-if="!canWrite" data-testid="s27-verify-required">
        <LoungeAuthNotice
          reason="verify"
          message="이메일 인증을 마친 연구원만 라운지에 글을 쓸 수 있어요. 가입할 때 받은 인증 메일을 확인해 주세요."
        />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s27-not-found">
        <EmptyState title="글을 찾을 수 없어요" description="삭제됐거나 주소가 잘못된 글이에요.">
          <template #action>
            <RouterLink to="/lounge" class="btn btn-outline-light btn-sm touch-btn">
              라운지로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="forbidden" data-testid="s27-forbidden">
        <EmptyState
          title="수정할 수 없는 글이에요"
          description="작성자만 이 글을 수정할 수 있어요."
        >
          <template #action>
            <RouterLink :to="cancelTarget" class="btn btn-outline-light btn-sm touch-btn">
              글로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s27-error">
        <ErrorState :error="loadError" title="글을 불러오지 못했어요" @retry="loadForm" />
      </Panel>

      <Panel v-else as="section" accent="lounge">
        <form
          class="d-flex flex-column gap-3"
          novalidate
          data-testid="s27-form"
          @submit.prevent="submit"
        >
          <fieldset class="d-flex flex-column gap-2">
            <legend class="form-label small text-ink-muted mb-1">카테고리</legend>
            <div
              v-if="isConferencePost"
              class="d-flex align-items-center gap-2"
              data-testid="s27-category-fixed"
            >
              <PostCategoryBadge category="conference" />
              <span class="small text-ink-muted">학회 토론 글은 카테고리를 바꿀 수 없어요.</span>
            </div>
            <div v-else class="d-flex gap-2" role="radiogroup">
              <label
                v-for="key in WRITABLE_CATEGORIES"
                :key="key"
                class="btn btn-sm touch-btn category-option"
                :class="{ 'category-option-on': category === key }"
              >
                <input
                  v-model="category"
                  type="radio"
                  class="visually-hidden"
                  name="category"
                  :value="key"
                  :data-testid="`s27-category-${key}`"
                />
                {{ POST_CATEGORY_LABELS[key] }}
              </label>
            </div>
            <p
              v-if="errors.category"
              class="small text-danger mb-0"
              data-testid="s27-error-category"
            >
              {{ errors.category }}
            </p>
          </fieldset>

          <div class="d-flex flex-column gap-1">
            <label for="s27-title" class="form-label small text-ink-muted mb-0">제목</label>
            <input
              id="s27-title"
              ref="titleInput"
              v-model="title"
              type="text"
              class="form-control lounge-input"
              :class="{ 'is-invalid': errors.title }"
              :maxlength="POST_TITLE_MAX_LENGTH"
              placeholder="무엇이 궁금한지 한 줄로 적어 주세요"
              :aria-invalid="Boolean(errors.title)"
              :aria-describedby="errors.title ? 's27-title-error' : undefined"
              data-testid="s27-title"
            />
            <p
              v-if="errors.title"
              id="s27-title-error"
              class="small text-danger mb-0"
              data-testid="s27-error-title"
            >
              {{ errors.title }}
            </p>
          </div>

          <div class="d-flex flex-column gap-1">
            <div class="d-flex align-items-center justify-content-between gap-2">
              <label for="s27-body" class="form-label small text-ink-muted mb-0"
                >본문 (마크다운)</label
              >
              <button
                type="button"
                class="btn btn-sm btn-outline-light touch-btn"
                :aria-pressed="showPreview"
                data-testid="s27-preview-toggle"
                @click="showPreview = !showPreview"
              >
                {{ showPreview ? "편집" : "미리보기" }}
              </button>
            </div>
            <div v-if="showPreview" class="preview-box p-3" data-testid="s27-preview">
              <MarkdownView v-if="body.trim()" :source="body" />
              <p v-else class="small text-ink-muted mb-0">미리 볼 내용이 없어요.</p>
            </div>
            <textarea
              v-show="!showPreview"
              id="s27-body"
              ref="bodyInput"
              v-model="body"
              class="form-control lounge-input body-input"
              :class="{ 'is-invalid': errors.body }"
              rows="12"
              :maxlength="POST_BODY_MAX_LENGTH"
              placeholder="실험에서 본 것, 예상과 달랐던 점, 궁금한 점을 적어 주세요."
              :aria-invalid="Boolean(errors.body)"
              :aria-describedby="errors.body ? 's27-body-error' : undefined"
              data-testid="s27-body"
            />
            <div class="d-flex justify-content-between small">
              <p
                v-if="errors.body"
                id="s27-body-error"
                class="text-danger mb-0"
                data-testid="s27-error-body"
              >
                {{ errors.body }}
              </p>
              <span class="ms-auto text-ink-subtle font-mono">
                {{ body.length.toLocaleString() }} / {{ POST_BODY_MAX_LENGTH.toLocaleString() }}
              </span>
            </div>
          </div>

          <div class="d-flex flex-column gap-1">
            <SimulatorStatePreview
              v-if="attachment"
              :state="attachment"
              removable
              data-testid="s27-attachment"
              @remove="removeAttachment"
            />
            <p
              v-else-if="handoffSlugWithoutState"
              class="small text-ink-muted mb-0"
              data-testid="s27-attachment-empty"
            >
              이 실험에는 첨부할 시뮬레이터 상태가 아직 없어요.
              <RouterLink :to="`/experiments/${handoffSlugWithoutState}`"
                >실험으로 돌아가기</RouterLink
              >
            </p>
            <p
              v-if="errors.simulator_state || attachmentTooLarge"
              class="small text-danger mb-0"
              data-testid="s27-error-simulator"
            >
              {{ errors.simulator_state ?? ATTACHMENT_TOO_LARGE_MESSAGE }}
            </p>
          </div>

          <p
            v-if="formError"
            class="small text-danger mb-0"
            role="alert"
            data-testid="s27-form-error"
          >
            {{ formError }}
          </p>

          <div class="d-flex justify-content-end gap-2">
            <RouterLink :to="cancelTarget" class="btn btn-outline-light touch-btn">취소</RouterLink>
            <button
              type="submit"
              class="btn lounge-btn touch-btn"
              :disabled="submitting"
              data-testid="s27-submit"
            >
              {{ submitting ? "저장 중…" : isEdit ? "수정하기" : "올리기" }}
            </button>
          </div>
        </form>
      </Panel>
    </div>
  </div>
</template>

<style scoped>
.lounge-page {
  background:
    radial-gradient(
      circle at 82% 6%,
      color-mix(in srgb, var(--color-building-lounge) 12%, transparent),
      transparent 50%
    ),
    var(--color-base);
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.lounge-input {
  background-color: var(--color-device);
  border-color: var(--color-line);
  color: var(--color-ink-strong);
}

.lounge-input::placeholder {
  color: var(--color-ink-subtle);
}

.body-input {
  font-family: var(--font-mono, monospace);
  min-height: 16rem;
}

.preview-box {
  min-height: 16rem;
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.category-option {
  border: 1px solid var(--color-line);
  background-color: var(--color-card);
  color: var(--color-ink-muted);
  min-width: 4.5rem;
}

.category-option-on {
  border-color: var(--color-building-lounge);
  background-color: var(--color-building-lounge);
  color: var(--color-base);
  font-weight: 700;
}

.category-option:focus-within {
  box-shadow: 0 0 0 0.2rem color-mix(in srgb, var(--color-building-lounge) 45%, transparent);
}

.lounge-btn {
  background-color: var(--color-building-lounge);
  border-color: var(--color-building-lounge);
  color: var(--color-base);
  font-weight: 700;
}
</style>
