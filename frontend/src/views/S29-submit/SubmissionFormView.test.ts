import { enableAutoUnmount, flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as conferenceApi from "@/api/conference";
import { SUBMISSION_TYPE_KEYS } from "@/api/conference";
import { SIMULATORS } from "@/simulators";
import { apiError, deferred, type AuthMode } from "@/views/S22-lounge/loungeTestUtils";
import { describeConfigError } from "@/views/S28-submission/submissionFormat";
import { makeSubmission, mountRoute } from "@/views/S28-submission/submissionTestUtils";

import SubmissionFormView from "./SubmissionFormView.vue";

vi.mock("@/api/conference", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/conference")>()),
  getSubmission: vi.fn(),
  createSubmission: vi.fn(),
  updateSubmission: vi.fn(),
}));

const api = vi.mocked(conferenceApi);

enableAutoUnmount(afterEach);
beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.restoreAllMocks());

const mountS29 = (path = "/conference/submit", auth: AuthMode = "user", nickname?: string) =>
  mountRoute(path, { form: SubmissionFormView }, auth, nickname);

type Wrapper = Awaited<ReturnType<typeof mountS29>>["wrapper"];

const at = (wrapper: Wrapper, id: string) => wrapper.find(`[data-testid='${id}']`);

async function pick(wrapper: Wrapper, type: string): Promise<void> {
  await at(wrapper, `s29-type-${type}`).setValue(true);
  await flushPromises();
}
async function write(wrapper: Wrapper, title: string, abstract: string): Promise<void> {
  await at(wrapper, "s29-title").setValue(title);
  await at(wrapper, "s29-abstract").setValue(abstract);
}
async function send(wrapper: Wrapper): Promise<void> {
  await at(wrapper, "s29-form").trigger("submit");
  await flushPromises();
}

describe("S29 학회 제출", () => {
  it("비로그인은 돌아올 주소와 함께 로그인으로 보낸다", async () => {
    const { router } = await mountS29("/conference/submit?edit=7", "anon");
    expect(router.currentRoute.value.path).toBe("/login");
    expect(router.currentRoute.value.query.redirect).toBe("/conference/submit?edit=7");
    expect(api.getSubmission).not.toHaveBeenCalled();
  });

  it.each(SUBMISSION_TYPE_KEYS)("%s 설정을 그대로 제출하고 S28로 간다", async (key) => {
    api.createSubmission.mockResolvedValue(makeSubmission({ id: 9, status: "reviewing" }));
    const confirm = vi.spyOn(window, "confirm");
    const { wrapper, router } = await mountS29();
    await pick(wrapper, key);
    await write(wrapper, "  제목  ", "설명");
    await send(wrapper);
    expect(api.createSubmission).toHaveBeenCalledWith({
      type_key: key,
      config: SIMULATORS[key].DEFAULT_CONFIG,
      title: "제목",
      abstract: "설명",
    });
    expect(router.currentRoute.value.path).toBe("/conference/9");
    expect(confirm).not.toHaveBeenCalled();
  });

  it("시뮬레이터에서 바꾼 값이 제출되고, 종류를 바꿨다 와도 남는다", async () => {
    api.createSubmission.mockResolvedValue(makeSubmission({ id: 9 }));
    const { wrapper } = await mountS29();
    await pick(wrapper, "cpu_scheduler");
    await at(wrapper, "algo-btn-RR").trigger("click");
    await at(wrapper, "quantum-input").setValue(7);
    await pick(wrapper, "hash_table");
    await pick(wrapper, "cpu_scheduler");
    await write(wrapper, "제목", "설명");
    await send(wrapper);
    expect(api.createSubmission.mock.calls[0]![0].config).toMatchObject({
      algorithm: "RR",
      quantum: 7,
    });
  });

  it("빈 칸, 넘친 글자, 고칠 곳이 있는 설정은 보내지 않고 자리에서 알린다", async () => {
    const { wrapper } = await mountS29();
    await send(wrapper);
    expect(at(wrapper, "s29-error-type").exists()).toBe(true);
    expect(at(wrapper, "s29-error-title").exists()).toBe(true);
    expect(at(wrapper, "s29-error-abstract").exists()).toBe(true);
    expect(document.activeElement).toBe(at(wrapper, "s29-type-cpu_scheduler").element);

    await pick(wrapper, "cpu_scheduler");
    await at(wrapper, "proc-burst-0").setValue(99);
    await write(wrapper, "가".repeat(101), "😀".repeat(2_000));
    await send(wrapper);
    expect(at(wrapper, "s29-error-config").text()).toContain("고쳐 주세요");
    expect(at(wrapper, "s29-error-title").text()).toContain("100자까지");
    // 서버처럼 이모지 하나를 한 글자로 센다
    expect(at(wrapper, "s29-error-abstract").exists()).toBe(false);
    expect(api.createSubmission).not.toHaveBeenCalled();
  });

  it("서버의 설정 오류를 화면의 칸 이름으로 보여 준다", async () => {
    api.createSubmission.mockRejectedValue(
      apiError(400, "VALIDATION_FAILED", "입력값을 확인해 주세요.", {
        details: { config: ["processes[0].burst: 31 is greater than the maximum of 30"] },
      }),
    );
    const { wrapper } = await mountS29();
    await pick(wrapper, "cpu_scheduler");
    await write(wrapper, "제목", "설명");
    await send(wrapper);
    expect(at(wrapper, "s29-error-config").text()).toBe(
      "프로세스 1번 실행: 30 이하로 맞춰 주세요.",
    );
    expect(describeConfigError("quantum: 'x' is not of type 'integer'")).toBe(
      "타임 퀀텀: 값의 형식이 맞지 않아요.",
    );
    expect(describeConfigError("설정은 4096바이트까지예요.")).toBe("설정은 4096바이트까지예요.");
  });

  it("보내는 중 또 눌러도 한 번만 보내고, 429면 기다릴 시간을 알린다", async () => {
    const pending = deferred<conferenceApi.SubmissionDetail>();
    api.createSubmission.mockReturnValue(pending.promise);
    const { wrapper } = await mountS29();
    await pick(wrapper, "db_index");
    await write(wrapper, "제목", "설명");
    await send(wrapper);
    await send(wrapper);
    expect(api.createSubmission).toHaveBeenCalledTimes(1);
    pending.reject(apiError(429, "RATE_LIMITED", "많아요", { retryAfter: 30 }));
    await flushPromises();
    expect(at(wrapper, "s29-form-error").text()).toContain("30초");
  });

  it("쓰던 중에만 떠날지 확인한다", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const { wrapper, router } = await mountS29();
    await write(wrapper, "제목", "");
    await router.push("/conference");
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/conference/submit");

    await write(wrapper, "", "");
    await router.push("/conference");
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/conference");
  });

  it("보내는 중 로그인이 풀리면 쓰던 글을 남긴 채 로그인을 안내한다", async () => {
    api.createSubmission.mockRejectedValue(apiError(401, "AUTH_REQUIRED"));
    const { wrapper } = await mountS29();
    await pick(wrapper, "db_index");
    await write(wrapper, "제목", "설명");
    await send(wrapper);
    expect(at(wrapper, "lounge-login-notice").text()).toContain("로그인이 풀렸어요");
    expect(at(wrapper, "s29-title").element).toHaveProperty("value", "제목");
  });

  it("쓰던 중에만 새로고침·탭 닫기를 막는다", async () => {
    const blocksUnload = (): boolean => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    const { wrapper } = await mountS29();
    expect(blocksUnload()).toBe(false);
    await write(wrapper, "제목", "");
    expect(blocksUnload()).toBe(true);
  });

  it("반려된 내 제출물을 불러와 고치고, 바꾼 것이 없으면 보내지 않는다", async () => {
    api.getSubmission.mockResolvedValue(
      makeSubmission({ status: "rejected", review_note: "제목을 바꿔 주세요." }),
    );
    api.updateSubmission.mockResolvedValue(makeSubmission({ status: "reviewing" }));
    const { wrapper, router } = await mountS29("/conference/submit?edit=7");
    expect(at(wrapper, "s29-edit-notice").text()).toContain("다시 검수 중");
    expect(at(wrapper, "s29-edit-notice").text()).toContain("제목을 바꿔 주세요.");

    await send(wrapper);
    expect(at(wrapper, "s29-form-error").text()).toBe("바꾼 내용이 없어요.");
    expect(api.updateSubmission).not.toHaveBeenCalled();

    await at(wrapper, "s29-title").setValue("새 제목");
    await send(wrapper);
    expect(api.updateSubmission).toHaveBeenCalledWith(
      7,
      expect.objectContaining({
        title: "새 제목",
        config: expect.objectContaining({ algorithm: "RR", quantum: 1 }) as unknown,
      }),
    );
    expect(router.currentRoute.value.path).toBe("/conference/7");
  });

  it("고르지 않은 종류의 설정만 만졌으면 바꾼 것이 없다고 본다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission({ status: "rejected" }));
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const { wrapper, router } = await mountS29("/conference/submit?edit=7");
    await at(wrapper, "quantum-input").setValue(7);
    await pick(wrapper, "hash_table");
    await at(wrapper, "ht-capacity-input").setValue(16);
    await pick(wrapper, "cpu_scheduler");

    // 고른 종류의 설정을 만졌으면 바꾼 것이다
    await router.push("/conference");
    expect(confirm).toHaveBeenCalledTimes(1);

    await at(wrapper, "quantum-input").setValue(1);
    await send(wrapper);
    expect(at(wrapper, "s29-form-error").text()).toBe("바꾼 내용이 없어요.");
    expect(api.updateSubmission).not.toHaveBeenCalled();
    await router.push("/conference");
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/conference");
  });

  it("채택된 것·남의 것·없는 것은 폼 대신 이유를 보여 준다", async () => {
    api.getSubmission.mockResolvedValueOnce(makeSubmission());
    const accepted = await mountS29("/conference/submit?edit=7");
    expect(at(accepted.wrapper, "s29-accepted").exists()).toBe(true);

    api.getSubmission.mockResolvedValueOnce(makeSubmission());
    const other = await mountS29("/conference/submit?edit=7", "user", "다른 사람");
    expect(at(other.wrapper, "s29-not-mine").exists()).toBe(true);

    api.getSubmission.mockRejectedValueOnce(apiError(404, "NOT_FOUND"));
    const missing = await mountS29("/conference/submit?edit=7");
    expect(at(missing.wrapper, "s29-not-found").exists()).toBe(true);

    const invalid = await mountS29("/conference/submit?edit=abc");
    expect(at(invalid.wrapper, "s29-not-found").exists()).toBe(true);
  });

  it("고치는 사이 채택되면(409) 쓰던 글을 남긴 채 이유를 알린다", async () => {
    api.getSubmission.mockResolvedValue(makeSubmission({ status: "reviewing" }));
    api.updateSubmission.mockRejectedValue(apiError(409, "INVALID_STATE"));
    const { wrapper } = await mountS29("/conference/submit?edit=7");
    await at(wrapper, "s29-title").setValue("새 제목");
    await send(wrapper);
    expect(at(wrapper, "s29-form-error").text()).toContain("채택돼서 수정할 수 없어요");
    expect(at(wrapper, "s29-title").element).toHaveProperty("value", "새 제목");
  });
});
