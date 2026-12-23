import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { panelLabFor } from "..";
import GraphLab, { type GraphLabState } from "./GraphLab.vue";

type Lab = ReturnType<typeof mount>;
const get = (wrapper: Lab, id: string) => wrapper.get(`[data-testid='${id}']`);
const text = (wrapper: Lab, id: string) => get(wrapper, id).text().replace(/\s+/g, " ");
const has = (wrapper: Lab, id: string) => wrapper.find(`[data-testid='${id}']`).exists();
const order = (wrapper: Lab) =>
  get(wrapper, "graph-order")
    .findAll("li")
    .map((item) => item.text())
    .join("");
const waiting = (wrapper: Lab) =>
  get(wrapper, "graph-board")
    .findAll("li")
    .map((item) => item.text())
    .join("");

/** 다음 걸음까지 기다린다. */
async function next(wrapper: Lab, count = 1): Promise<void> {
  for (let i = 0; i < count; i++) {
    vi.advanceTimersByTime(1500);
    await wrapper.vm.$nextTick();
  }
}

describe("GraphLab", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("그래프 탐색 실험에 등록돼 있다", () => {
    expect(panelLabFor("graph-traversal")).not.toBeNull();
  });

  it("BFS는 줄 맨 앞부터 가고 보물까지 2칸짜리 길을 찾는다", async () => {
    const wrapper = mount(GraphLab);
    await get(wrapper, "graph-player-BFS").trigger("click");
    expect(waiting(wrapper)).toBe("A");
    await next(wrapper, 2);
    expect(waiting(wrapper)).toBe("CDE");
    expect(text(wrapper, "graph-message")).toBe(
      "줄 맨 앞 B로 가요. 새로 본 D, E에 표시하고 맨 뒤에 세워요",
    );
    expect(get(wrapper, "graph-room-E").text()).toContain("2칸");

    await next(wrapper, 4);
    expect(order(wrapper)).toBe("ABCDEF");
    expect(text(wrapper, "graph-message")).toBe("찾았어요! BFS가 찾은 길은 2칸이에요 A-C-F");
    expect(text(wrapper, "graph-record-BFS")).toContain("A-C-F · 방 6곳 방문");
    wrapper.unmount();
  });

  it("DFS는 D에서 되돌아오고, 보물을 찾으면 멈췄다가 끝까지 이어 간다", async () => {
    const wrapper = mount(GraphLab);
    await get(wrapper, "graph-player-DFS").trigger("click");
    await next(wrapper, 3);
    expect(waiting(wrapper)).toBe("ABD");
    await next(wrapper);
    expect(waiting(wrapper)).toBe("AB");
    expect(text(wrapper, "graph-message")).toContain("D에서 막혔어요");
    await next(wrapper, 2);
    expect(text(wrapper, "graph-message")).toBe("찾았어요! DFS가 찾은 길은 3칸이에요 A-B-E-F");

    await next(wrapper, 3);
    expect(order(wrapper)).toBe("ABDEF");
    expect(text(wrapper, "graph-play")).toBe("▶ 끝까지");
    await get(wrapper, "graph-play").trigger("click");
    await next(wrapper);
    expect(order(wrapper)).toBe("ABDEFC");
    expect(text(wrapper, "graph-message")).toBe("6곳을 모두 방문했어요");
    // 끝까지 가도 견주기에는 보물을 찾은 때의 값이 남는다.
    expect(text(wrapper, "graph-record-DFS")).toContain("방 5곳 방문");
    wrapper.unmount();
  });

  it("두 방법으로 모두 찾으면 결과를 견주고, 지도를 바꾸면 기록을 비운다", async () => {
    const wrapper = mount(GraphLab);
    const both = async () => {
      for (const player of ["BFS", "DFS"]) {
        await get(wrapper, `graph-player-${player}`).trigger("click");
        await next(wrapper, 9);
      }
    };
    await get(wrapper, "graph-player-BFS").trigger("click");
    await next(wrapper, 9);
    expect(has(wrapper, "graph-verdict")).toBe(false);
    await both();
    expect(text(wrapper, "graph-verdict")).toBe(
      "같은 지도인데 길이가 달라요. 간선 길이가 같을 때 최단 경로를 보장하는 것은 BFS예요.",
    );

    await get(wrapper, "graph-map-tree").trigger("click");
    expect(has(wrapper, "graph-records")).toBe(false);
    await both();
    expect(text(wrapper, "graph-verdict")).toContain("방문한 방 수가 달라요");
    wrapper.unmount();
  });

  it("직접 찾을 때는 이어진 방만 누를 수 있고, 더 짧은 길이 있으면 알려 준다", async () => {
    const wrapper = mount(GraphLab);
    expect(get(wrapper, "graph-room-F").attributes("disabled")).toBeDefined();
    for (const room of ["B", "E", "F"]) {
      await get(wrapper, `graph-room-${room}`).trigger("click");
    }
    expect(text(wrapper, "graph-message")).toBe(
      "찾았어요! 내가 찾은 길은 3칸이에요. 2칸짜리 길도 있어요 A-B-E-F",
    );
    await get(wrapper, "graph-reset").trigger("click");
    expect(order(wrapper)).toBe("A");
    expect(text(wrapper, "graph-message")).toContain("이어진 방을 눌러");

    for (const room of ["C", "F"]) await get(wrapper, `graph-room-${room}`).trigger("click");
    expect(text(wrapper, "graph-message")).toContain("가장 짧은 길이에요");
    expect(text(wrapper, "graph-record-ME")).toContain("A-C-F · 방 3곳 방문");
    wrapper.unmount();
  });

  it("직접 찾을 때 이미 갈 수 있던 옆방도 빠뜨리지 않고 알려 준다", async () => {
    const wrapper = mount(GraphLab);
    for (const room of ["B", "D", "C", "E"]) {
      await get(wrapper, `graph-room-${room}`).trigger("click");
    }
    expect(text(wrapper, "graph-message")).toBe("E에 왔어요. 바로 옆 F로 갈 수 있어요");
    wrapper.unmount();
  });

  it("BFS에서 이미 표시한 이웃은 다시 세우지 않는다고 알려 준다", async () => {
    const wrapper = mount(GraphLab);
    await get(wrapper, "graph-player-BFS").trigger("click");
    for (let i = 0; i < 5; i++) await get(wrapper, "graph-step").trigger("click");
    expect(text(wrapper, "graph-message")).toBe(
      "줄 맨 앞 E로 가요. 이웃 F는 이미 표시해서 다시 세우지 않아요",
    );
    wrapper.unmount();
  });

  it("받아 둔 상태로 다시 열면 지도·걸음·기록에서 멈춘 채 이어진다", async () => {
    const first = mount(GraphLab);
    await get(first, "graph-map-ring").trigger("click");
    await get(first, "graph-player-BFS").trigger("click");
    await next(first, 6);
    await get(first, "graph-player-DFS").trigger("click");
    await next(first, 3);
    const state = (first.vm as unknown as { getLabState: () => GraphLabState }).getLabState();
    first.unmount();

    const second = mount(GraphLab, { props: { initialState: state } });
    expect(get(second, "graph-map-ring").attributes("aria-pressed")).toBe("true");
    expect(get(second, "graph-player-DFS").attributes("aria-pressed")).toBe("true");
    expect(waiting(second)).toBe("ABC");
    expect(text(second, "graph-record-BFS")).toContain("A-G-F");
    await next(second, 3);
    expect(waiting(second)).toBe("ABC");

    await get(second, "graph-play").trigger("click");
    await next(second);
    expect(waiting(second)).toBe("ABCD");
    second.unmount();
  });

  it("한 걸음씩 갈 수 있고, 초기화하면 출발 전으로 돌아가되 기록은 남는다", async () => {
    const wrapper = mount(GraphLab);
    await get(wrapper, "graph-player-DFS").trigger("click");
    for (let i = 0; i < 6; i++) await get(wrapper, "graph-step").trigger("click");
    expect(order(wrapper)).toBe("ABDEF");
    await get(wrapper, "graph-reset").trigger("click");
    expect(order(wrapper)).toBe("");
    expect(text(wrapper, "graph-play")).toBe("▶ 시작");
    expect(has(wrapper, "graph-record-DFS")).toBe(true);
    await next(wrapper, 2);
    expect(order(wrapper)).toBe("");
    wrapper.unmount();
  });

  it("조작할 때마다 활동을 알리고, 화면을 떠나면 더 진행하지 않는다", async () => {
    const wrapper = mount(GraphLab);
    await get(wrapper, "graph-player-BFS").trigger("click");
    await next(wrapper, 2);
    expect(wrapper.emitted("activity")!.length).toBeGreaterThanOrEqual(3);
    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
