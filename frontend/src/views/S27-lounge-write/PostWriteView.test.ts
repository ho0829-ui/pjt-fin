import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { RouterView } from "vue-router";

import * as loungeApi from "@/api/lounge";
import { stateByteLength } from "@/simulators/simulatorState";
import { SIMULATOR_STATE_MAX_BYTES } from "@/simulators/types";
import { S27_HANDOFF_STORAGE_KEY, useExperimentHandoffStore } from "@/stores/experimentHandoff";

import {
  apiError,
  deferred,
  makeLoungeRouter,
  makePost,
  setupAuth,
  type AuthMode,
} from "../S22-lounge/loungeTestUtils";
import PostWriteView from "./PostWriteView.vue";

vi.mock("@/api/lounge", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/lounge")>();
  return { ...actual, getPost: vi.fn(), createPost: vi.fn(), updatePost: vi.fn() };
});

const api = vi.mocked(loungeApi);

const CPU_STATE = {
  type: "cpu_scheduler",
  config: {
    algorithm: "RR",
    quantum: 2,
    context_switch: 0,
    processes: [{ id: "P1", arrival: 0, burst: 5 }],
  },
  t: 7,
  ready_queue: [],
  running: null,
  remaining: {},
  gantt: [],
} as const;

// 화면마다 window에 beforeunload 리스너를 다므로, 테스트가 끝나면 언마운트해 다음 테스트에 남지 않게 한다.
enableAutoUnmount(afterEach);

/** 라우트 이탈 가드(onBeforeRouteLeave)가 동작하도록 실제 앱처럼 RouterView 안에 띄운다. */
const RoutedApp = defineComponent({ render: () => h(RouterView) });

async function mountS27(
  path = "/lounge/write",
  auth: AuthMode = "user",
  options: {
    handoff?: { experimentSlug: string; simulatorState: unknown };
    attachTo?: HTMLElement;
  } = {},
) {
  const pinia = await setupAuth(auth);
  if (options.handoff) {
    // S13 "이 실험 질문하기"와 같은 경로: 저장소 + sessionStorage
    useExperimentHandoffStore().setQuestionAttachment(options.handoff as never);
  }
  const router = makeLoungeRouter({ write: PostWriteView });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(RoutedApp, {
    global: { plugins: [pinia, router] },
    attachTo: options.attachTo,
  });
  await flushPromises();
  return { wrapper, router };
}

/** 새로고침·탭 닫기 때 브라우저가 보내는 beforeunload를 흉내 내고, 경고를 요청했는지 돌려준다. */
function fireBeforeUnload(): boolean {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

async function fill(
  wrapper: Awaited<ReturnType<typeof mountS27>>["wrapper"],
  title: string,
  body: string,
) {
  await wrapper.find("[data-testid='s27-title']").setValue(title);
  await wrapper.find("[data-testid='s27-body']").setValue(body);
}

describe("S27 PostWriteView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
  });

  it("S13 첨부를 불러와 미리보기하고, 실험 slug와 함께 simulator_state로 보낸 뒤 S26으로 이동한다", async () => {
    api.createPost.mockResolvedValue(makePost({ id: 42 }));
    const { wrapper, router } = await mountS27("/lounge/write?experiment=cpu-scheduling", "user", {
      handoff: { experimentSlug: "cpu-scheduling", simulatorState: CPU_STATE },
    });

    const preview = wrapper.find("[data-testid='s27-attachment']");
    expect(preview.text()).toContain("CPU 스케줄링");
    expect(preview.text()).toContain("RR · 퀀텀 2 · t=7");
    // 보내기 전까지는 새로고침해도 남도록 저장해 둔다
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).not.toBeNull();

    await fill(wrapper, "RR 질문", "왜 느려지나요?");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();

    expect(api.createPost).toHaveBeenCalledWith({
      category: "question",
      title: "RR 질문",
      body: "왜 느려지나요?",
      simulator_state: { ...CPU_STATE, experiment_slug: "cpu-scheduling" },
    });
    expect(router.currentRoute.value.path).toBe("/lounge/posts/42");
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  });

  it("'첨부 빼기'를 누르면 미리보기가 사라지고 첨부 없이 보낸다", async () => {
    api.createPost.mockResolvedValue(makePost({ id: 43 }));
    const { wrapper } = await mountS27("/lounge/write?experiment=cpu-scheduling", "user", {
      handoff: { experimentSlug: "cpu-scheduling", simulatorState: CPU_STATE },
    });

    await wrapper.find("[data-testid='sim-preview-remove']").trigger("click");
    expect(wrapper.find("[data-testid='s27-attachment']").exists()).toBe(false);
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();

    await wrapper.find("[data-testid='s27-category-free']").setValue(true);
    await fill(wrapper, "자유 글", "본문");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.createPost).toHaveBeenCalledWith({
      category: "free",
      title: "자유 글",
      body: "본문",
      simulator_state: null,
    });
  });

  it("experiment 쿼리가 없거나 다르면 남아 있던 첨부를 쓰지 않는다", async () => {
    const { wrapper } = await mountS27("/lounge/write", "user", {
      handoff: { experimentSlug: "cpu-scheduling", simulatorState: CPU_STATE },
    });
    expect(wrapper.find("[data-testid='s27-attachment']").exists()).toBe(false);
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
  });

  it("학회 카테고리는 작성 화면에서 고를 수 없다", async () => {
    const { wrapper } = await mountS27();
    expect(wrapper.find("[data-testid='s27-category-question']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s27-category-free']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s27-category-conference']").exists()).toBe(false);
  });

  it("제목·본문이 비면 요청하지 않고 필드 안내를 보여 준다", async () => {
    const { wrapper } = await mountS27();
    await fill(wrapper, "   ", "");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.createPost).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='s27-error-title']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s27-error-body']").exists()).toBe(true);
  });

  it("400 필드 오류를 각 입력 아래에 보여 준다(시뮬레이터 상태 4KB 포함)", async () => {
    api.createPost.mockRejectedValue(
      apiError(400, "VALIDATION_FAILED", "입력값을 확인해 주세요.", {
        details: {
          title: ["100자 이하로 입력해 주세요."],
          simulator_state: ["시뮬레이터 상태는 4096바이트 이하여야 해요."],
        },
      }),
    );
    const { wrapper, router } = await mountS27();
    await fill(wrapper, "제목", "본문");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[data-testid='s27-error-title']").text()).toBe(
      "100자 이하로 입력해 주세요.",
    );
    expect(wrapper.find("[data-testid='s27-error-simulator']").text()).toContain("4096바이트");
    expect(wrapper.find("[data-testid='s27-form-error']").text()).toContain("입력한 내용");
    expect(router.currentRoute.value.path).toBe("/lounge/write");
  });

  it("429는 쓰기 제한 안내를 보여 준다", async () => {
    api.createPost.mockRejectedValue(apiError(429, "RATE_LIMITED", "많아요", { retryAfter: 12 }));
    const { wrapper } = await mountS27();
    await fill(wrapper, "제목", "본문");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-testid='s27-form-error']").text()).toContain("12초");
  });

  it("제출 중에는 버튼을 막고 두 번 보내지 않는다", async () => {
    const pending = deferred<ReturnType<typeof makePost>>();
    api.createPost.mockReturnValue(pending.promise);
    const { wrapper } = await mountS27();
    await fill(wrapper, "제목", "본문");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    expect(wrapper.find("[data-testid='s27-submit']").attributes("disabled")).toBeDefined();
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    expect(api.createPost).toHaveBeenCalledTimes(1);
    pending.resolve(makePost({ id: 9 }));
    await flushPromises();
  });

  it("미리보기는 정화된 마크다운으로 보여 준다", async () => {
    const { wrapper } = await mountS27();
    await fill(wrapper, "제목", "**굵게** <img src=x onerror=alert(1)>");
    await wrapper.find("[data-testid='s27-preview-toggle']").trigger("click");
    const preview = wrapper.find("[data-testid='s27-preview']");
    expect(preview.find("strong").text()).toBe("굵게");
    expect((preview.element as HTMLElement).querySelector("img")).toBeNull();
  });

  it("수정 모드: 기존 글을 불러와 title·body는 항상, 첨부는 그대로 두고 PATCH한 뒤 S26으로 이동한다", async () => {
    api.getPost.mockResolvedValue(
      makePost({
        id: 7,
        is_mine: true,
        category: "question",
        title: "옛 제목",
        body: "옛 본문",
        simulator_state: { ...CPU_STATE, experiment_slug: "cpu-scheduling" },
      }),
    );
    api.updatePost.mockResolvedValue(makePost({ id: 7 }));
    const { wrapper, router } = await mountS27("/lounge/posts/7/edit");

    expect(api.getPost).toHaveBeenCalledWith(7);
    expect((wrapper.find("[data-testid='s27-title']").element as HTMLInputElement).value).toBe(
      "옛 제목",
    );
    expect(wrapper.find("[data-testid='s27-attachment']").exists()).toBe(true);

    await wrapper.find("[data-testid='s27-title']").setValue("새 제목");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.updatePost).toHaveBeenCalledWith(7, { title: "새 제목", body: "옛 본문" });
    expect(router.currentRoute.value.path).toBe("/lounge/posts/7");
  });

  it("수정 모드: 첨부를 빼면 simulator_state: null, 카테고리를 바꾸면 category를 보낸다", async () => {
    api.getPost.mockResolvedValue(
      makePost({ id: 7, is_mine: true, category: "question", simulator_state: CPU_STATE }),
    );
    api.updatePost.mockResolvedValue(makePost({ id: 7 }));
    const { wrapper } = await mountS27("/lounge/posts/7/edit");

    await wrapper.find("[data-testid='sim-preview-remove']").trigger("click");
    await wrapper.find("[data-testid='s27-category-free']").setValue(true);
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.updatePost).toHaveBeenCalledWith(7, {
      title: makePost().title,
      body: makePost().body,
      category: "free",
      simulator_state: null,
    });
  });

  it("수정 모드: 학회 토론 글은 카테고리를 고정하고 보내지 않는다", async () => {
    api.getPost.mockResolvedValue(makePost({ id: 8, is_mine: true, category: "conference" }));
    api.updatePost.mockResolvedValue(makePost({ id: 8 }));
    const { wrapper } = await mountS27("/lounge/posts/8/edit");
    expect(wrapper.find("[data-testid='s27-category-fixed']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s27-category-question']").exists()).toBe(false);

    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.updatePost).toHaveBeenCalledWith(8, {
      title: makePost().title,
      body: makePost().body,
    });
  });

  it("수정 모드: 작성자가 아니면 403 안내, 없는 글이면 404 안내", async () => {
    api.getPost.mockResolvedValue(makePost({ id: 7, is_mine: false }));
    const notMine = await mountS27("/lounge/posts/7/edit");
    expect(notMine.wrapper.find("[data-testid='s27-forbidden']").exists()).toBe(true);
    expect(notMine.wrapper.find("[data-testid='s27-form']").exists()).toBe(false);

    api.getPost.mockRejectedValue(apiError(404, "NOT_FOUND"));
    const missing = await mountS27("/lounge/posts/99/edit");
    expect(missing.wrapper.find("[data-testid='s27-not-found']").exists()).toBe(true);
  });

  it("수정 모드: 서버 403(작성자 아님)은 폼 안내로 보여 준다", async () => {
    api.getPost.mockResolvedValue(makePost({ id: 7, is_mine: true }));
    api.updatePost.mockRejectedValue(apiError(403, "FORBIDDEN", "작성자만 할 수 있어요."));
    const { wrapper } = await mountS27("/lounge/posts/7/edit");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-testid='s27-form-error']").text()).toContain("작성자만");
  });

  it("비로그인은 로그인 안내(돌아올 경로 포함), 미인증은 인증 안내를 보여 준다", async () => {
    const anon = await mountS27("/lounge/write?experiment=cpu-scheduling", "anon", {
      handoff: { experimentSlug: "cpu-scheduling", simulatorState: CPU_STATE },
    });
    expect(anon.wrapper.find("[data-testid='s27-login-required']").exists()).toBe(true);
    expect(anon.wrapper.find("[data-testid='lounge-login-link']").attributes("href")).toBe(
      "/login?redirect=/lounge/write?experiment=cpu-scheduling",
    );
    // 로그인 뒤 돌아와서 쓸 수 있게 첨부를 남겨 둔다
    expect(sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).not.toBeNull();

    const unverified = await mountS27("/lounge/write", "unverified");
    expect(unverified.wrapper.find("[data-testid='s27-verify-required']").exists()).toBe(true);
    expect(unverified.wrapper.find("[data-testid='s27-form']").exists()).toBe(false);
  });

  describe("떠날 때 작성 중 경고", () => {
    let confirmSpy: ReturnType<typeof vi.spyOn>;

    beforeEach(() => {
      confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    });

    const formlessCases: Array<{
      name: string;
      path: string;
      auth: AuthMode;
      testId: string;
      setup?: () => void;
    }> = [
      {
        name: "비로그인",
        path: "/lounge/write?experiment=cpu-scheduling",
        auth: "anon",
        testId: "s27-login-required",
      },
      {
        name: "이메일 미인증",
        path: "/lounge/write",
        auth: "unverified",
        testId: "s27-verify-required",
      },
      {
        name: "남의 글(403)",
        path: "/lounge/posts/7/edit",
        auth: "user",
        testId: "s27-forbidden",
        setup: () => api.getPost.mockResolvedValue(makePost({ id: 7, is_mine: false })),
      },
      {
        name: "없는 글(404)",
        path: "/lounge/posts/99/edit",
        auth: "user",
        testId: "s27-not-found",
        setup: () => api.getPost.mockRejectedValue(apiError(404, "NOT_FOUND")),
      },
      {
        name: "잘못된 id",
        path: "/lounge/posts/abc/edit",
        auth: "user",
        testId: "s27-not-found",
      },
      {
        name: "불러오기 오류",
        path: "/lounge/posts/7/edit",
        auth: "user",
        testId: "s27-error",
        setup: () => api.getPost.mockRejectedValue(apiError(500, "INTERNAL_ERROR")),
      },
    ];

    it.each(formlessCases)(
      "$name: 폼이 없으면 확인 창과 beforeunload 경고 없이 떠난다",
      async ({ path, auth, testId, setup }) => {
        setup?.();
        const { wrapper, router } = await mountS27(path, auth);
        expect(wrapper.find(`[data-testid='${testId}']`).exists()).toBe(true);
        expect(wrapper.find("[data-testid='s27-form']").exists()).toBe(false);

        expect(fireBeforeUnload()).toBe(false);
        await router.push("/lounge");
        await flushPromises();
        expect(confirmSpy).not.toHaveBeenCalled();
        expect(router.currentRoute.value.path).toBe("/lounge");
      },
    );

    it("폼을 열고 아무것도 바꾸지 않았으면 경고 없이 떠난다", async () => {
      const { router } = await mountS27("/lounge/write?experiment=cpu-scheduling", "user", {
        handoff: { experimentSlug: "cpu-scheduling", simulatorState: CPU_STATE },
      });
      expect(fireBeforeUnload()).toBe(false);
      await router.push("/lounge");
      expect(confirmSpy).not.toHaveBeenCalled();
      expect(router.currentRoute.value.path).toBe("/lounge");
    });

    it("작성 중이면 확인 창과 beforeunload 경고가 뜨고, 취소하면 머문다", async () => {
      const { wrapper, router } = await mountS27();
      await wrapper.find("[data-testid='s27-title']").setValue("쓰는 중");

      expect(fireBeforeUnload()).toBe(true);
      await router.push("/lounge");
      expect(confirmSpy).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/lounge/write");

      confirmSpy.mockReturnValue(true);
      await router.push("/lounge");
      expect(confirmSpy).toHaveBeenCalledTimes(2);
      expect(router.currentRoute.value.path).toBe("/lounge");
    });

    it("수정 모드에서 값을 바꾸면 경고가 뜨고, 저장해 이동할 때는 뜨지 않는다", async () => {
      api.getPost.mockResolvedValue(makePost({ id: 7, is_mine: true }));
      api.updatePost.mockResolvedValue(makePost({ id: 7 }));
      const { wrapper, router } = await mountS27("/lounge/posts/7/edit");
      expect(fireBeforeUnload()).toBe(false);

      await wrapper.find("[data-testid='s27-body']").setValue("고친 본문");
      expect(fireBeforeUnload()).toBe(true);
      await router.push("/lounge");
      expect(confirmSpy).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/lounge/posts/7/edit");

      await wrapper.find("[data-testid='s27-form']").trigger("submit");
      await flushPromises();
      expect(confirmSpy).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/lounge/posts/7");
    });
  });

  it("검증에 실패하면 첫 오류 칸으로 포커스를 옮긴다(미리보기 중이면 편집으로 돌아간다)", async () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    try {
      const { wrapper } = await mountS27("/lounge/write", "user", { attachTo: host });
      await wrapper.find("[data-testid='s27-form']").trigger("submit");
      await flushPromises();
      expect(document.activeElement).toBe(wrapper.find("[data-testid='s27-title']").element);

      await wrapper.find("[data-testid='s27-title']").setValue("제목");
      await wrapper.find("[data-testid='s27-preview-toggle']").trigger("click");
      expect(wrapper.find("[data-testid='s27-preview']").exists()).toBe(true);
      await wrapper.find("[data-testid='s27-form']").trigger("submit");
      await flushPromises();
      expect(api.createPost).not.toHaveBeenCalled();
      expect(wrapper.find("[data-testid='s27-preview']").exists()).toBe(false);
      expect(document.activeElement).toBe(wrapper.find("[data-testid='s27-body']").element);
    } finally {
      host.remove();
    }
  });

  it("실험 slug를 더하면 4KB를 넘는 첨부는 보내기 전에 안내하고, 첨부를 빼면 보낼 수 있다", async () => {
    // 상태 자체는 4KB 안(S13·저장소 검사 통과)이지만 experiment_slug를 더하면 넘는 경계값
    const nearLimit: Record<string, unknown> = { ...CPU_STATE, pad: "" };
    nearLimit.pad = "x".repeat(SIMULATOR_STATE_MAX_BYTES - 10 - stateByteLength(nearLimit));
    expect(stateByteLength(nearLimit)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    expect(stateByteLength({ ...nearLimit, experiment_slug: "cpu-scheduling" })).toBeGreaterThan(
      SIMULATOR_STATE_MAX_BYTES,
    );

    api.createPost.mockResolvedValue(makePost({ id: 44 }));
    const { wrapper } = await mountS27("/lounge/write?experiment=cpu-scheduling", "user", {
      handoff: { experimentSlug: "cpu-scheduling", simulatorState: nearLimit },
    });
    expect(wrapper.find("[data-testid='s27-attachment']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s27-error-simulator']").text()).toContain("4096바이트");

    await fill(wrapper, "제목", "본문");
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.createPost).not.toHaveBeenCalled();

    await wrapper.find("[data-testid='sim-preview-remove']").trigger("click");
    expect(wrapper.find("[data-testid='s27-error-simulator']").exists()).toBe(false);
    await wrapper.find("[data-testid='s27-form']").trigger("submit");
    await flushPromises();
    expect(api.createPost).toHaveBeenCalledWith(
      expect.objectContaining({ title: "제목", simulator_state: null }),
    );
  });
});
