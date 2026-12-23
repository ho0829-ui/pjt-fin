import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { useDemoStore } from "@/stores/demo";

import DemoDirector from "./DemoDirector.vue";

const { runs } = vi.hoisted(() => ({ runs: [] as string[] }));
vi.mock("./scenes", () => ({
  EXPERIMENT_SLUG: "cpu-scheduling",
  DEMO_BEATS: ["하나", "둘", "셋"].map((scene, i) => ({
    scene,
    board: i === 1 ? "team" : undefined,
    tech: i > 0 ? ["Three.js"] : undefined,
    run: async (ctx: {
      caption: (value: string) => void;
      spotlight: (testId: string, text: string) => Promise<void>;
    }) => {
      runs.push(scene);
      if (i === 2) await ctx.spotlight("target", "여기를 눌러 보세요");
      ctx.caption(`${scene} 장면`);
    },
  })),
}));
const { complete, list } = vi.hoisted(() => ({ complete: vi.fn(), list: vi.fn() }));
vi.mock("@/api/advisor", () => ({
  listAdvisorAssignments: list,
  completeAdvisorAssignment: complete,
}));

let wrapper: ReturnType<typeof mount> | null = null;
let now = 0;

function press(key: string, target: EventTarget = window): void {
  now += 1000;
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  Object.defineProperty(event, "timeStamp", { value: now });
  target.dispatchEvent(event);
}

async function open(): Promise<void> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:all(.*)", component: { template: "<div />" } }],
  });
  wrapper = mount(DemoDirector, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
}

const body = (testId: string) => document.querySelector(`[data-testid="${testId}"]`);

beforeEach(() => {
  runs.length = 0;
  now = 0;
  sessionStorage.clear();
  setActivePinia(createPinia());
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("")));
  list.mockReset().mockResolvedValue({ assignments: [], nextCursor: null });
  complete.mockReset().mockResolvedValue({});
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  window.history.replaceState(null, "", "/");
  vi.unstubAllGlobals();
});

describe("발표 화면", () => {
  it("?demo로 열었을 때만 켜지고, 끝내면 그 탭에서 다시 켜지지 않는다", () => {
    expect(useDemoStore().active).toBe(false);

    window.history.replaceState(null, "", "/?demo");
    setActivePinia(createPinia());
    expect(useDemoStore().active).toBe(true);

    window.history.replaceState(null, "", "/campus");
    setActivePinia(createPinia());
    expect(useDemoStore().active).toBe(true);
    useDemoStore().exit();
    setActivePinia(createPinia());
    expect(useDemoStore().active).toBe(false);
  });

  it("화살표·PageDown·Space로 앞뒤 장면을 오간다", async () => {
    await open();
    expect(body("demo-standby")).not.toBeNull();
    press("ArrowRight");
    press("PageDown");
    press(" ");
    press(" ");
    press("ArrowLeft");
    await flushPromises();
    expect(runs).toEqual(["하나", "둘", "셋", "둘"]);
    expect(body("demo-caption")?.textContent).toContain("둘 장면");
  });

  it("같은 기술이 이어지면 이름표를 다시 그리지 않는다", async () => {
    await open();
    press("ArrowRight");
    press("ArrowRight");
    await flushPromises();
    const tags = body("demo-tech");
    expect(tags?.textContent).toBe("Three.js");
    press("ArrowRight");
    await flushPromises();
    expect(body("demo-tech")).toBe(tags);
  });

  it("설명 보드와 누를 곳 강조는 그 장면에서만 보인다", async () => {
    const target = document.createElement("button");
    target.dataset.testid = "target";
    target.getClientRects = () => [{}] as unknown as DOMRectList;
    document.body.append(target);
    await open();
    press("ArrowRight");
    press("ArrowRight");
    await flushPromises();
    expect(body("demo-board-team")?.textContent).toContain("둘이서");
    press("ArrowRight");
    await flushPromises();
    expect(body("demo-spot")?.textContent).toContain("여기를 눌러 보세요");
    press("ArrowLeft");
    await flushPromises();
    expect(body("demo-spot")).toBeNull();
    target.remove();
  });

  it("글을 쓰는 중에는 화살표와 Space를 넘김으로 보지 않는다", async () => {
    await open();
    const input = document.createElement("textarea");
    document.body.append(input);
    input.value = "질문";
    press("ArrowRight", input);
    press(" ", input);
    expect(runs).toEqual([]);
    input.value = "";
    press("ArrowRight", input);
    expect(runs).toEqual(["하나"]);
    input.remove();
  });

  it("시작할 때 시연 실험의 지난 과제만 완료로 바꾼다", async () => {
    const auth = useAuthStore();
    auth.$patch({ me: { email_verified: true } } as never);
    vi.spyOn(auth, "isAuthenticated", "get").mockReturnValue(true);
    Object.defineProperty(auth, "ready", { value: Promise.resolve() });
    list.mockResolvedValue({
      assignments: [
        { id: 1, experiment_slug: "cpu-scheduling" },
        { id: 2, experiment_slug: "url-journey" },
      ],
      nextCursor: null,
    });
    await open();
    expect(complete.mock.calls).toEqual([[1]]);
  });
});
