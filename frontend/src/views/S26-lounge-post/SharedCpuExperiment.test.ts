import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import community from "../../../../backend/fixtures/community.json";
import { readSharedSetup, SHARED_SETUP_KEY } from "../S13-experiment/sharedSetup";
import { sharedCpuConfig } from "./sharedCpu";
import SharedCpuExperiment from "./SharedCpuExperiment.vue";

const samples = community.flatMap(({ model, fields }) =>
  model === "lounge.post" && "simulator_state" in fields && fields.simulator_state
    ? [{ title: fields.title, state: fields.simulator_state as unknown }]
    : [],
);
const quantumPost = samples.find(({ title }) => title?.startsWith("RR 퀀텀은 어떻게"))!;

function open() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:all(.*)", component: { template: "<div />" } }],
  });
  const push = vi.spyOn(router, "push");
  const wrapper = mount(SharedCpuExperiment, {
    props: { config: sharedCpuConfig(quantumPost.state)!, slug: "cpu-scheduling" },
    global: { plugins: [router] },
  });
  return { wrapper, push };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  window.history.replaceState(null, "");
});

describe("글 속 CPU 실험", () => {
  it("샘플 글의 첨부는 모두 글 안에서 돌릴 수 있다", () => {
    expect(samples.length).toBeGreaterThan(0);
    for (const { title, state } of samples) expect(sharedCpuConfig(state), title).not.toBeNull();
  });

  it("틀린 설정이나 다른 실험은 돌리지 않는다", () => {
    expect(sharedCpuConfig(null)).toBeNull();
    expect(sharedCpuConfig({ type: "hash_table", config: {} })).toBeNull();
    expect(sharedCpuConfig({ type: "cpu_scheduler", config: { quantum: 0 } })).toBeNull();
    expect(sharedCpuConfig({ type: "cpu_scheduler", config: { processes: "x" } })).toBeNull();
  });

  it("퀀텀을 바꾸면 글쓴이와 나란히 돌리고, 답변에 적힌 숫자가 나온다", async () => {
    const { wrapper } = open();
    expect(wrapper.findAll("[data-testid=shared-row]")).toHaveLength(1);
    await wrapper.find("[data-testid=shared-quantum]").setValue(3);
    await vi.advanceTimersByTimeAsync(20_000);
    const rows = wrapper.findAll("[data-testid=shared-row]").map((row) => row.text());
    expect(rows).toHaveLength(2);
    expect(rows[0]).toContain("13.75");
    expect(rows[1]).toContain("8.75");
    expect(wrapper.text()).toContain("글쓴이보다 평균 5.00만큼 덜 기다렸어요!");
    await wrapper.find("[data-testid=shared-reset]").trigger("click");
    expect(wrapper.findAll("[data-testid=shared-row]")).toHaveLength(1);
  });

  it("바꾼 설정을 들고 실험실로 간다", async () => {
    const { wrapper, push } = open();
    await wrapper.find("[data-testid=shared-quantum]").setValue(4);
    await wrapper.find("[data-testid=shared-open]").trigger("click");
    const target = push.mock.calls[0]![0] as { path: string; state: Record<string, string> };
    expect(target.path).toBe("/experiments/cpu-scheduling");
    window.history.replaceState({ [SHARED_SETUP_KEY]: target.state[SHARED_SETUP_KEY] }, "");
    expect(readSharedSetup("cpu_scheduler")?.config).toMatchObject({ algorithm: "RR", quantum: 4 });
    expect(readSharedSetup("hash_table")).toBeNull();
  });
});
