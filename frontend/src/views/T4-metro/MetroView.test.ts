import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as conceptsApi from "@/api/concepts";
import type { ConceptGraphItem } from "@/api/concepts";
import { ApiError } from "@/api/errors";
import * as myLabApi from "@/api/myLab";
import { useAuthStore } from "@/stores/auth";

import { layoutLine, searchConcepts, statusByConcept } from "./metroGraph";
import MetroView from "./MetroView.vue";

vi.mock("@/api/concepts");
vi.mock("@/api/myLab");

let nextId = 1;
function concept(
  slug: string,
  prerequisites: string[] = [],
  overrides: Partial<ConceptGraphItem> = {},
): ConceptGraphItem {
  return {
    id: nextId++,
    slug,
    name: slug,
    building_slug: "os",
    origin: "content",
    prerequisite_slugs: prerequisites,
    ...overrides,
  };
}

const names = (items: ConceptGraphItem[]) => new Map(items.map((c) => [c.slug, c.name]));

const GRAPH = [
  concept("process", [], { name: "프로세스" }),
  concept("scheduling", ["process"], { name: "CPU 스케줄링" }),
  concept("switch", ["process"], { name: "문맥 교환" }),
  concept("rr", ["switch", "scheduling"], { name: "라운드 로빈" }),
  concept("linux", ["process"], { name: "리눅스", origin: "collected" }),
  concept("acid", [], { name: "ACID", building_slug: "db" }),
  concept("compiler", [], { name: "컴파일러", building_slug: null, origin: "collected" }),
];

const DETAIL = {
  id: 1,
  slug: "rr",
  name: "라운드 로빈",
  summary: "시간 할당량만큼 돌아가며 실행한다.",
  building_slug: "os",
  sources: [{ source_url: "https://ko.wikipedia.org/wiki/x", license: "CC BY-SA 4.0" }],
  prerequisites: [{ id: 2, slug: "switch", name: "문맥 교환", building_slug: "os" }],
  next_concepts: [],
  experiments: [{ id: 5, slug: "cpu-lab", title: "CPU 스케줄링 실험실" }],
} as unknown as conceptsApi.ConceptDetail;

const serverError = () => new ApiError({ code: "INTERNAL_ERROR", message: "오류", status: 500 });

async function mountMetro(path = "/campus/terminal/metro", authenticated = false) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/metro", component: MetroView },
      { path: "/experiments/:slug", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  auth.initialized = true;
  if (authenticated) {
    auth.accessToken = "test";
    auth.me = { id: 1, nickname: "연구원" } as typeof auth.me;
  }
  const wrapper = mount(MetroView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(conceptsApi.getConceptGraph).mockResolvedValue(GRAPH);
  vi.mocked(conceptsApi.getConceptDetail).mockResolvedValue(DETAIL);
  vi.mocked(myLabApi.getMyProgress).mockResolvedValue([]);
});

describe("노선 배치", () => {
  it("선수 개념이 언제나 위에 있고, 가장 긴 가지가 줄기를 잇는다", () => {
    const items = GRAPH.filter((c) => c.building_slug === "os");
    const { stations, lanes } = layoutLine(items, names(GRAPH));
    const at = (slug: string) => stations.find((s) => s.concept.slug === slug)!;

    expect(stations).toHaveLength(items.length);
    for (const station of stations) {
      if (station.parent) expect(station.parent.row).toBeLessThan(station.row);
    }
    expect(at("switch").lane).toBe(0);
    expect(at("scheduling").lane).toBe(1);
    expect(at("rr").transfers).toEqual(["CPU 스케줄링"]);
    expect(lanes).toBe(2);
  });

  it("서로 선수로 물린 개념도 빠뜨리지 않고 한 번씩 놓는다", () => {
    const loop = [
      concept("a", ["b"]),
      concept("b", ["c"]),
      concept("c", ["a"]),
      concept("d", ["d"]),
    ];
    const { stations } = layoutLine(loop, names(loop));
    expect(stations.map((s) => s.concept.slug).sort()).toEqual(["a", "b", "c", "d"]);
  });

  it("실험 하나라도 마쳤으면 완료로 본다", () => {
    const status = statusByConcept([
      { status: "completed", concept_slugs: ["process"] },
      { status: "in_progress", concept_slugs: ["process", "rr"] },
      { status: "not_started", concept_slugs: ["switch"] },
    ] as unknown as myLabApi.MyProgressItem[]);
    expect(Object.fromEntries(status)).toEqual({ process: "completed", rr: "in_progress" });
  });

  it("띄어쓰기와 관계없이 이름과 영문으로 찾는다", () => {
    expect(searchConcepts(GRAPH, "라운드로빈").map((c) => c.slug)).toEqual(["rr"]);
    expect(searchConcepts(GRAPH, "compiler").map((c) => c.slug)).toEqual(["compiler"]);
    expect(searchConcepts(GRAPH, "  ")).toEqual([]);
  });
});

describe("T4 학습 노선도", () => {
  it("핵심 개념부터 보이고, 전체를 누르면 수집한 개념도 보인다", async () => {
    const { wrapper } = await mountMetro();
    // 공개된 실험이 없는 핵심 개념도 세므로 "실험 있는"이라고 부르지 않는다
    expect(wrapper.get("[data-testid='t4-core']").text()).toMatch(/^핵심 개념 \d+$/);
    expect(wrapper.find("[data-testid='t4-station-rr']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t4-station-linux']").exists()).toBe(false);
    await wrapper.get("[data-testid='t4-all']").trigger("click");
    expect(wrapper.find("[data-testid='t4-station-linux']").exists()).toBe(true);
    expect(myLabApi.getMyProgress).not.toHaveBeenCalled();
    expect(wrapper.get("[data-testid='t4-progress']").text()).toContain("로그인하면");
  });

  it("역을 누르면 설명과 실험이 열리고, Esc로 설명만 닫힌다", async () => {
    const { wrapper, router } = await mountMetro();
    await wrapper.get("[data-testid='t4-station-rr']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.focus).toBe("rr");
    const sheet = wrapper.get("[data-testid='t4-sheet']");
    expect(sheet.text()).toContain("시간 할당량");
    expect(sheet.text()).toContain("CC BY-SA 4.0");
    expect(wrapper.get("[data-testid='t4-experiment-cpu-lab']").attributes("href")).toBe(
      "/experiments/cpu-lab",
    );

    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    sheet.element.dispatchEvent(esc);
    await flushPromises();
    expect(esc.defaultPrevented).toBe(true);
    expect(router.currentRoute.value.query.focus).toBeUndefined();
  });

  it("다른 화면에서 focus로 들어오면 그 노선의 역을 연다", async () => {
    const { wrapper } = await mountMetro("/campus/terminal/metro?focus=linux");
    expect(wrapper.get("[data-testid='t4-station-linux']").attributes("aria-pressed")).toBe("true");
    expect(conceptsApi.getConceptDetail).toHaveBeenCalledWith("linux");
  });

  it("없는 개념으로 들어오면 알려 주고 노선도는 그대로 보인다", async () => {
    const { wrapper } = await mountMetro("/campus/terminal/metro?focus=nope");
    expect(wrapper.find("[data-testid='t4-focus-missing']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='t4-station-process']").exists()).toBe(true);
  });

  it("검색 결과를 누르면 그 역으로 간다", async () => {
    const { wrapper } = await mountMetro();
    await wrapper.get("[data-testid='t4-search']").setValue("acid");
    await wrapper.get("[data-testid='t4-result-acid']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='t4-line-db']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.find("[data-testid='t4-station-acid']").exists()).toBe(true);
  });

  it("로그인하면 지나온 역을 세고, 진행 기록만 실패하면 노선도는 남긴다", async () => {
    vi.mocked(myLabApi.getMyProgress).mockRejectedValueOnce(serverError());
    const { wrapper } = await mountMetro(undefined, true);
    expect(wrapper.find("[data-testid='t4-station-process']").exists()).toBe(true);
    vi.mocked(myLabApi.getMyProgress).mockResolvedValue([
      { status: "completed", concept_slugs: ["process"] },
    ] as unknown as myLabApi.MyProgressItem[]);
    await wrapper.get("[data-testid='t4-progress'] button").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='t4-progress']").text()).toContain("4개 역 중 1개");
    expect(wrapper.get("[data-testid='t4-station-process']").text()).toContain("완료");
  });

  it("노선도를 못 불러오면 다시 시도할 수 있다", async () => {
    vi.mocked(conceptsApi.getConceptGraph).mockRejectedValueOnce(serverError());
    const { wrapper } = await mountMetro();
    await wrapper.get("[data-testid='t4-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='t4-station-process']").exists()).toBe(true);
  });
});
