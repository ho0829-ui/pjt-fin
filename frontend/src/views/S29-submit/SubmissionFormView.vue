<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  RouterLink,
  useRoute,
  useRouter,
} from "vue-router";

import {
  createSubmission,
  getSubmission,
  updateSubmission,
  type SubmissionDetail,
  type SubmissionTypeKey,
} from "@/api/conference";
import { fieldErrors, normalizeApiError, type ApiError } from "@/api/errors";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import { experimentSlugForType } from "@/views/experimentTypePicture";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
import LoungeAuthNotice from "@/views/S22-lounge/LoungeAuthNotice.vue";
import { parsePostId } from "@/views/S22-lounge/loungeFormat";
import { TYPE_FILTERS, typeMeta } from "@/views/S23-conference/galleryQuery";
import ConfigSimulator from "@/views/S28-submission/ConfigSimulator.vue";
import {
  canEdit,
  CONFIG_TOO_LARGE_MESSAGE,
  configKey,
  countChars,
  describeConfigError,
  describeSubmissionError,
  fullConfig,
  isConfigTooLarge,
  REVIEW_NOTICE,
  SUBMISSION_ABSTRACT_MAX_LENGTH,
  SUBMISSION_TITLE_MAX_LENGTH,
} from "@/views/S28-submission/submissionFormat";

type FieldKey = "type_key" | "config" | "title" | "abstract";
/** 폼 대신 보여 줄 안내 */
type Blocked = "not-found" | "not-mine" | "accepted";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

/** `?edit=`이 있으면 수정이다. 숫자가 아니면 null */
const isEdit = computed(() => route.query.edit !== undefined);
const editId = computed(() => (isEdit.value ? parsePostId(route.query.edit) : null));

const loading = ref(true);
const blocked = ref<Blocked | null>(null);
const loadError = ref<ApiError | null>(null);
const original = ref<SubmissionDetail | null>(null);
const formReady = ref(false);

const typeKey = ref<SubmissionTypeKey | null>(null);
/** 종류를 바꿨다가 돌아와도 고친 설정이 남도록 종류별로 둔다. */
const configs = ref<Partial<Record<SubmissionTypeKey, unknown>>>({});
const configInvalid = ref(false);
const title = ref("");
const abstract = ref("");
const showPreview = ref(false);

const submitting = ref(false);
const submitted = ref(false);
const errors = ref<Partial<Record<FieldKey, string[]>>>({});
const formError = ref<string | null>(null);
const loginPrompt = ref(false);
const acceptedMeanwhile = ref(false);

let loadSeq = 0;

const typeSection = ref<HTMLElement | null>(null);
const configSection = ref<HTMLElement | null>(null);
const titleInput = ref<HTMLInputElement | null>(null);
const abstractInput = ref<HTMLTextAreaElement | null>(null);

/** 되돌릴 설정. 수정 중인 종류면 냈던 설정, 아니면 기본값 */
function baseConfig(key: SubmissionTypeKey): Record<string, unknown> {
  return fullConfig(key, original.value?.type_key === key ? original.value.config : {});
}

const config = computed(() =>
  typeKey.value ? (configs.value[typeKey.value] ?? baseConfig(typeKey.value)) : null,
);
/** 내는 것은 고른 종류의 설정뿐이라 다른 종류에서 만진 값은 세지 않는다. */
const configChanged = computed(
  () => typeKey.value !== null && configKey(config.value) !== configKey(baseConfig(typeKey.value)),
);
const changed = computed(
  () =>
    configInvalid.value ||
    configChanged.value ||
    title.value !== (original.value?.title ?? "") ||
    abstract.value !== (original.value?.abstract ?? "") ||
    (original.value !== null && typeKey.value !== original.value.type_key),
);
const dirty = computed(() => formReady.value && !submitted.value && changed.value);

const titleLength = computed(() => countChars(title.value.trim()));
const abstractLength = computed(() => countChars(abstract.value));

const backTo = computed(() =>
  editId.value !== null ? `/conference/${editId.value}` : "/conference",
);

const typeCards = TYPE_FILTERS.map((type) => ({
  ...type,
  slug: experimentSlugForType(type.key),
  style: { "--tile": buildingColorVar(type.building) },
}));

const BLOCKED_TEXT: Record<Blocked, { title: string; description: string }> = {
  "not-found": {
    title: "제출물을 찾을 수 없어요",
    description: "삭제됐거나 주소가 잘못된 제출물이에요.",
  },
  "not-mine": {
    title: "수정할 수 없는 제출물이에요",
    description: "작성자만 이 제출물을 수정할 수 있어요.",
  },
  accepted: {
    title: "채택된 제출물은 수정할 수 없어요",
    description: "학회장에 공개된 뒤에는 설정과 설명이 바뀌지 않아요.",
  },
};

function resetForm(): void {
  formReady.value = false;
  blocked.value = null;
  loadError.value = null;
  original.value = null;
  typeKey.value = null;
  configs.value = {};
  configInvalid.value = false;
  title.value = "";
  abstract.value = "";
  showPreview.value = false;
  submitting.value = false;
  submitted.value = false;
  errors.value = {};
  formError.value = null;
  loginPrompt.value = false;
  acceptedMeanwhile.value = false;
}

async function load(): Promise<void> {
  const seq = ++loadSeq;
  loading.value = true;
  resetForm();

  await authStore.ready;
  if (seq !== loadSeq) return;
  if (!authStore.isAuthenticated) {
    void router.replace({ path: "/login", query: { redirect: route.fullPath } });
    return;
  }
  if (!isEdit.value) {
    formReady.value = true;
    loading.value = false;
    return;
  }
  if (editId.value === null) {
    blocked.value = "not-found";
    loading.value = false;
    return;
  }

  try {
    const detail = await getSubmission(editId.value);
    if (seq !== loadSeq) return;
    if (detail.author?.nickname !== authStore.me?.nickname) {
      blocked.value = "not-mine";
    } else if (!canEdit(detail.status)) {
      blocked.value = "accepted";
    } else {
      original.value = detail;
      typeKey.value = typeMeta(detail.type_key)?.key ?? null;
      title.value = detail.title;
      abstract.value = detail.abstract;
      formReady.value = true;
    }
  } catch (err: unknown) {
    if (seq !== loadSeq) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 404) blocked.value = "not-found";
    else loadError.value = apiError;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

function clearError(field: FieldKey): void {
  if (errors.value[field]) errors.value = { ...errors.value, [field]: undefined };
}

function onConfigChange(value: unknown): void {
  if (!typeKey.value) return;
  configInvalid.value = value === null;
  if (value !== null) configs.value = { ...configs.value, [typeKey.value]: value };
  clearError("config");
}

watch(typeKey, () => {
  configInvalid.value = false;
  clearError("type_key");
  clearError("config");
});
watch(title, () => clearError("title"));
watch(abstract, () => clearError("abstract"));

function lengthError(name: string, max: number): string {
  return `${name} ${max.toLocaleString()}자까지 쓸 수 있어요.`;
}

function validate(): boolean {
  const next: Partial<Record<FieldKey, string[]>> = {};
  if (!typeKey.value) next.type_key = ["실험 종류를 골라 주세요."];
  else if (configInvalid.value) next.config = ["실험 설정에 뜬 안내를 보고 값을 고쳐 주세요."];
  else if (isConfigTooLarge(config.value)) next.config = [CONFIG_TOO_LARGE_MESSAGE];
  if (!title.value.trim()) next.title = ["제목을 입력해 주세요."];
  else if (titleLength.value > SUBMISSION_TITLE_MAX_LENGTH) {
    next.title = [lengthError("제목은", SUBMISSION_TITLE_MAX_LENGTH)];
  }
  if (!abstract.value.trim()) next.abstract = ["설명을 입력해 주세요."];
  else if (abstractLength.value > SUBMISSION_ABSTRACT_MAX_LENGTH) {
    next.abstract = [lengthError("설명은", SUBMISSION_ABSTRACT_MAX_LENGTH)];
  }
  errors.value = next;
  return Object.keys(next).length === 0;
}

/** 화면 위에서 아래 순서로 첫 오류 자리에 포커스를 옮긴다. */
async function focusFirstError(): Promise<void> {
  const { type_key: typeError, config: configError, title: titleError } = errors.value;
  const onlyAbstract = !typeError && !configError && !titleError && errors.value.abstract;
  if (onlyAbstract) showPreview.value = false;
  await nextTick();
  if (typeError) typeSection.value?.querySelector("input")?.focus();
  else if (configError) configSection.value?.focus();
  else if (titleError) titleInput.value?.focus();
  else if (onlyAbstract) abstractInput.value?.focus();
}

function applySubmitError(err: unknown): void {
  const apiError = normalizeApiError(err);
  if (apiError.status === 401) {
    loginPrompt.value = true;
    return;
  }
  if (apiError.status === 409) {
    acceptedMeanwhile.value = true;
    formError.value = "그사이 채택돼서 수정할 수 없어요.";
    return;
  }
  if (apiError.code !== "VALIDATION_FAILED") {
    formError.value = describeSubmissionError(apiError);
    return;
  }
  const next: Partial<Record<FieldKey, string[]>> = {};
  const rest: string[] = [];
  for (const [key, messages] of Object.entries(fieldErrors(apiError))) {
    const root = key.split(".")[0];
    if (root === "config") {
      next.config = [...(next.config ?? []), ...messages.map(describeConfigError)];
    } else if (root === "type_key" || root === "title" || root === "abstract") {
      next[root] = messages;
    } else {
      rest.push(...messages);
    }
  }
  errors.value = next;
  formError.value =
    rest[0] ??
    (Object.keys(next).length > 0 ? "표시된 곳을 고친 뒤 다시 내 주세요." : apiError.message);
  void focusFirstError();
}

async function submit(): Promise<void> {
  if (submitting.value || !formReady.value) return;
  formError.value = null;
  loginPrompt.value = false;
  acceptedMeanwhile.value = false;
  if (!validate() || !typeKey.value) {
    void focusFirstError();
    return;
  }
  if (original.value && !changed.value) {
    formError.value = "바꾼 내용이 없어요.";
    return;
  }

  const seq = loadSeq;
  const payload = {
    type_key: typeKey.value,
    config: config.value,
    title: title.value.trim(),
    abstract: abstract.value,
  };
  submitting.value = true;
  try {
    const saved = original.value
      ? await updateSubmission(original.value.id, payload)
      : await createSubmission(payload);
    if (seq !== loadSeq) return;
    submitted.value = true;
    // 검수 중이라는 안내는 옮겨 간 S28이 보여 준다. 뒤로 가기로 빈 폼에 돌아오지 않게 바꿔 끼운다.
    void router.replace(`/conference/${saved.id}`);
  } catch (err: unknown) {
    if (seq === loadSeq) applySubmitError(err);
  } finally {
    if (seq === loadSeq) submitting.value = false;
  }
}

function confirmLeave(): boolean {
  return !dirty.value || window.confirm("작성 중인 내용이 사라져요. 이 화면을 떠날까요?");
}
onBeforeRouteLeave(confirmLeave);
onBeforeRouteUpdate(confirmLeave);

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return;
  event.preventDefault();
  event.returnValue = "";
}

watch([isEdit, editId], () => void load(), { immediate: true });

onMounted(() => window.addEventListener("beforeunload", onBeforeUnload));
onBeforeUnmount(() => {
  loadSeq += 1;
  window.removeEventListener("beforeunload", onBeforeUnload);
});
</script>

<template>
  <div class="page-shell accent-conference" data-testid="view-s29">
    <PageBar
      :title="isEdit ? '제출물 수정' : '실험 제출'"
      accent="var(--color-building-conference)"
      :back-to="backTo"
      :back-label="isEdit ? '제출물로' : '학회장'"
      back-testid="s29-back"
    />

    <div class="page-body d-flex flex-column gap-4">
      <Panel v-if="loading" data-testid="s29-loading">
        <LoadingState :label="isEdit ? '제출물을 불러오는 중…' : '제출 화면을 준비하는 중…'" />
      </Panel>

      <Panel v-else-if="blocked" :data-testid="`s29-${blocked}`">
        <EmptyState
          :title="BLOCKED_TEXT[blocked].title"
          :description="BLOCKED_TEXT[blocked].description"
        >
          <template #action>
            <RouterLink
              :to="blocked === 'not-found' ? '/conference' : backTo"
              class="btn btn-outline-light btn-sm"
            >
              {{ blocked === "not-found" ? "학회장으로 돌아가기" : "제출물 보기" }}
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s29-error">
        <ErrorState :error="loadError" title="제출물을 불러오지 못했어요" @retry="load" />
      </Panel>

      <template v-else>
        <p
          v-if="original"
          class="tint-box small px-4 py-3 mb-0"
          role="status"
          data-testid="s29-edit-notice"
        >
          수정하면 다시 검수 중이 돼요. {{ REVIEW_NOTICE }}
          <span v-if="original.review_note" class="d-block mt-1">
            검수 의견: <span class="review-note">{{ original.review_note }}</span>
          </span>
        </p>

        <section ref="typeSection" class="d-flex flex-column gap-3">
          <h2 id="s29-type-title" class="section-title">실험 종류</h2>
          <div class="type-grid" role="radiogroup" aria-labelledby="s29-type-title">
            <label
              v-for="type in typeCards"
              :key="type.key"
              class="pic-card type-card"
              :class="{ 'is-active': typeKey === type.key }"
              :style="type.style"
            >
              <input
                v-model="typeKey"
                type="radio"
                name="submission-type"
                class="visually-hidden"
                :value="type.key"
                :data-testid="`s29-type-${type.key}`"
              />
              <span class="color-banner pic-card__banner">
                <span class="pic-card__label">{{ type.label }}</span>
                <ExperimentPicture :slug="type.slug" />
              </span>
            </label>
          </div>
          <p
            v-if="errors.type_key"
            class="small text-danger mb-0"
            role="alert"
            data-testid="s29-error-type"
          >
            {{ errors.type_key[0] }}
          </p>
        </section>

        <section
          v-if="typeKey"
          ref="configSection"
          class="config-section d-flex flex-column gap-3"
          tabindex="-1"
          aria-labelledby="s29-config-title"
        >
          <ConfigSimulator
            :key="typeKey"
            :type-key="typeKey"
            :config="config"
            :reset-to="baseConfig(typeKey)"
            :reset-label="
              original?.type_key === typeKey
                ? '제출했던 설정으로 되돌리기'
                : '기본 설정으로 되돌리기'
            "
            @change="onConfigChange"
          >
            <div>
              <h2 id="s29-config-title" class="section-title">실험 설정</h2>
              <p class="small text-ink-muted mb-0">
                값을 바꾸고 바로 실행해 보세요. 이대로 제출돼요.
              </p>
            </div>
          </ConfigSimulator>
          <ul
            v-if="errors.config"
            class="small text-danger mb-0 ps-3"
            role="alert"
            data-testid="s29-error-config"
          >
            <li v-for="message in errors.config" :key="message">{{ message }}</li>
          </ul>
        </section>

        <Panel as="section">
          <form
            class="d-flex flex-column gap-4"
            novalidate
            data-testid="s29-form"
            @submit.prevent="submit"
          >
            <h2 class="section-title">제목과 설명</h2>
            <div class="d-flex flex-column gap-1">
              <label for="s29-title" class="form-label fw-bold text-ink-strong mb-0">제목</label>
              <input
                id="s29-title"
                ref="titleInput"
                v-model="title"
                type="text"
                class="form-control title-input"
                :class="{ 'is-invalid': errors.title }"
                placeholder="무엇을 보여 주는 실험인지 한 줄로 적어 주세요"
                :aria-invalid="Boolean(errors.title)"
                :aria-describedby="errors.title ? 's29-title-error' : undefined"
                data-testid="s29-title"
              />
              <div class="d-flex justify-content-between gap-2 small">
                <p
                  v-if="errors.title"
                  id="s29-title-error"
                  class="text-danger mb-0"
                  data-testid="s29-error-title"
                >
                  {{ errors.title[0] }}
                </p>
                <span
                  class="ms-auto font-mono"
                  :class="
                    titleLength > SUBMISSION_TITLE_MAX_LENGTH ? 'text-danger' : 'text-ink-subtle'
                  "
                >
                  {{ titleLength }} / {{ SUBMISSION_TITLE_MAX_LENGTH }}
                </span>
              </div>
            </div>

            <div class="d-flex flex-column gap-1">
              <div class="d-flex align-items-center justify-content-between gap-2">
                <label for="s29-abstract" class="form-label fw-bold text-ink-strong mb-0">
                  설명 (마크다운)
                </label>
                <button
                  type="button"
                  class="btn btn-sm btn-outline-light"
                  :aria-pressed="showPreview"
                  data-testid="s29-preview-toggle"
                  @click="showPreview = !showPreview"
                >
                  {{ showPreview ? "편집" : "미리보기" }}
                </button>
              </div>
              <div v-if="showPreview" class="soft-box preview-box p-3" data-testid="s29-preview">
                <MarkdownView v-if="abstract.trim()" :source="abstract" />
                <p v-else class="small text-ink-muted mb-0">미리 볼 내용이 없어요.</p>
              </div>
              <textarea
                v-show="!showPreview"
                id="s29-abstract"
                ref="abstractInput"
                v-model="abstract"
                class="form-control abstract-input"
                :class="{ 'is-invalid': errors.abstract }"
                rows="8"
                placeholder="어떤 설정이고, 실행하면 무엇을 볼 수 있는지 적어 주세요."
                :aria-invalid="Boolean(errors.abstract)"
                :aria-describedby="errors.abstract ? 's29-abstract-error' : undefined"
                data-testid="s29-abstract"
              />
              <div class="d-flex justify-content-between gap-2 small">
                <p
                  v-if="errors.abstract"
                  id="s29-abstract-error"
                  class="text-danger mb-0"
                  data-testid="s29-error-abstract"
                >
                  {{ errors.abstract[0] }}
                </p>
                <span
                  class="ms-auto font-mono"
                  :class="
                    abstractLength > SUBMISSION_ABSTRACT_MAX_LENGTH
                      ? 'text-danger'
                      : 'text-ink-subtle'
                  "
                >
                  {{ abstractLength.toLocaleString() }} /
                  {{ SUBMISSION_ABSTRACT_MAX_LENGTH.toLocaleString() }}
                </span>
              </div>
            </div>

            <LoungeAuthNotice
              v-if="loginPrompt"
              reason="login"
              message="로그인이 풀렸어요. 쓰던 글을 복사해 둔 뒤 다시 로그인해 주세요."
            />
            <p
              v-if="formError"
              class="small text-danger mb-0"
              role="alert"
              data-testid="s29-form-error"
            >
              {{ formError }}
              <RouterLink v-if="acceptedMeanwhile" :to="backTo" class="notice-link">
                제출물 보기
              </RouterLink>
            </p>

            <div class="d-flex flex-wrap align-items-center justify-content-end gap-2">
              <span v-if="!original" class="small text-ink-muted me-auto">{{ REVIEW_NOTICE }}</span>
              <RouterLink :to="backTo" class="btn btn-outline-light px-4">취소</RouterLink>
              <button
                type="submit"
                class="btn btn-light px-4"
                :disabled="submitting"
                data-testid="s29-submit"
              >
                {{ submitting ? "보내는 중…" : original ? "수정해서 다시 내기" : "제출하기" }}
              </button>
            </div>
          </form>
        </Panel>
      </template>
    </div>
  </div>
</template>

<style scoped>
.type-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1rem;
}

@media (min-width: 992px) {
  .type-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.type-card {
  cursor: pointer;
}

.type-card .pic-card__label {
  word-break: keep-all;
}

@media (max-width: 575.98px) {
  .type-card .pic-card__banner {
    height: 5.5rem;
  }

  .type-card .pic-card__banner > :deep(svg) {
    width: 4rem;
  }
}

.type-card.is-active {
  outline: 3px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.type-card:focus-within {
  outline: 3px solid var(--color-building-conference);
  outline-offset: 2px;
}

.type-card.is-active:focus-within {
  outline-color: var(--color-ink-strong);
}

.config-section {
  scroll-margin-top: 5rem;
}

.config-section:focus {
  outline: none;
}

.title-input {
  font-size: 1.125rem;
  font-weight: 700;
}

.abstract-input {
  min-height: 12rem;
  padding: 1rem;
  line-height: 1.7;
  border-radius: 1rem;
}

.preview-box {
  min-height: 12rem;
}

.review-note {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
