import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";
import { isStateWithinByteLimit } from "@/simulators/simulatorState";

import {
  describeFrame,
  friendlyConfigError,
  groupCells,
  LOG_STEPS,
  logSliderToValue,
  overlaps,
  valueToLogSlider,
} from "./dbIndexHelpers";
import DbIndexSimulator from "./DbIndexSimulator.vue";

const { run, toSimulatorState } = SIMULATORS.db_index;
const id = (name: string) => `[data-testid='${name}']`;
const num = (value: number) => value.toLocaleString("ko-KR");

describe("dbIndexHelpers", () => {
  it("로그 슬라이더는 양 끝이 정확하고 눈금 → 값 → 눈금이 되돌아온다", () => {
    for (const [min, max] of [
      [1_000, 1_000_000],
      [0.0001, 1],
    ] as const) {
      expect(logSliderToValue(0, min, max)).toBe(min);
      expect(logSliderToValue(LOG_STEPS, min, max)).toBe(max);
      for (let position = 0; position <= LOG_STEPS; position++) {
        const value = logSliderToValue(position, min, max);
        expect(value).toBeGreaterThanOrEqual(min);
        expect(value).toBeLessThanOrEqual(max);
        expect(Math.abs(valueToLogSlider(value, min, max) - position)).toBeLessThanOrEqual(1);
      }
    }
    expect(valueToLogSlider(Number.NaN, 1, 10)).toBe(0);
  });

  it("데이터 페이지를 최대 200칸으로 빈틈없이 묶고 경계 페이지를 알맞은 칸에 넣는다", () => {
    const cells = groupCells(1_000, 200);
    expect(cells).toHaveLength(200);
    expect(cells[0]).toEqual([0, 4]);
    expect(cells.at(-1)).toEqual([995, 999]);
    expect(overlaps(cells[0]!, [[4, 4]])).toBe(true);
    expect(overlaps(cells[1]!, [[4, 4]])).toBe(false);

    // 나누어떨어지지 않아도 이어진다
    const uneven = groupCells(333, 200);
    uneven.slice(1).forEach((cell, i) => expect(cell[0]).toBe(uneven[i]![1] + 1));
    expect(uneven.at(-1)![1]).toBe(332);
    expect(groupCells(5, 200)).toHaveLength(5);
  });

  it("장면 설명은 트리 → 리프 → 데이터 순서로 바뀐다", () => {
    const result = run({ index: "btree", query: "range", selectivity: 0.01 });
    const at = (phase: string) => result.frames.findIndex((f) => f.phase === phase);
    expect(describeFrame(result, at("descend"))).toContain("트리 1층(전체 3층)");
    expect(describeFrame(result, at("leaf_scan"))).toContain("리프");
    expect(describeFrame(result, result.frames.length - 1)).toContain("상대 시간 4,048");
  });

  it("엔진 오류의 필드 이름을 화면 이름으로 바꾼다", () => {
    expect(friendlyConfigError("rows_per_page는 10~200 정수")).toBe(
      "페이지당 행 수: 10~200 정수 범위로 입력해 주세요.",
    );
  });
});

describe("DbIndexSimulator", () => {
  it("범위 밖 값이면 안내를 표시하고 실행을 막는다", async () => {
    const wrapper = mount(DbIndexSimulator);
    await wrapper.find(id("db-rows-input")).setValue("999");
    expect(wrapper.find(id("db-config-error")).text()).toContain("행 수");
    expect(wrapper.find(id("db-play-btn")).attributes("disabled")).toBeDefined();
    expect(wrapper.find(id("db-step-btn")).attributes("disabled")).toBeDefined();
    expect(wrapper.emitted("metricsChange")!.at(-1)).toEqual([null]);

    await wrapper.find(id("db-rows-input")).setValue("");
    expect(wrapper.find(id("db-config-error")).exists()).toBe(true);
  });

  it("선택도는 범위 조회일 때만 바꿀 수 있다", async () => {
    const wrapper = mount(DbIndexSimulator);
    expect(wrapper.find(id("db-selectivity-slider")).attributes("disabled")).toBeDefined();
    expect(wrapper.find(id("db-selectivity-input")).attributes("disabled")).toBeDefined();
    await wrapper.find(id("db-query-range")).trigger("click");
    expect(wrapper.find(id("db-selectivity-slider")).attributes("disabled")).toBeUndefined();
    expect(wrapper.find(id("db-selectivity-input")).attributes("disabled")).toBeUndefined();
  });

  it("인덱스가 없으면 사서가 앞에서부터 훑고 끝 값이 엔진과 같다", async () => {
    const expected = run({ index: "none" });
    const wrapper = mount(DbIndexSimulator, { props: { initialConfig: { index: "none" } } });
    expect(wrapper.find(id("db-tree")).exists()).toBe(false);
    expect(wrapper.find(id("db-librarian")).attributes("style")).toContain("left: 0%");

    await wrapper.find(id("db-step-btn")).trigger("click");
    expect(wrapper.find(id("db-pages-read")).text()).toBe(num(expected.frames[1]!.pages_read));
    expect(wrapper.find(id("db-rows-fetched")).text()).toBe("확인 중");
    const cells = wrapper.find(id("db-page-grid")).findAll(".page-cell");
    expect(cells).toHaveLength(200);
    expect(cells[0]!.classes()).toContain("cell-visited");
    expect(cells.at(-1)!.classes()).not.toContain("cell-visited");

    await wrapper.find(id("db-finish-btn")).trigger("click");
    expect(wrapper.find(id("db-pages-read")).text()).toBe(num(expected.pages_read));
    expect(wrapper.find(id("db-time")).text()).toBe(num(expected.relative_time));
    expect(wrapper.find(id("db-librarian")).attributes("style")).toContain("left: 100%");
    expect(wrapper.find(id("db-rows-fetched")).text()).toBe("1");
  });

  it("B+트리는 높이만큼 층을 그리고 경로 순서대로 내려가며 리프 구간을 보여 준다", async () => {
    const initialConfig = { index: "btree", query: "range", selectivity: 0.01 } as const;
    const expected = run(initialConfig);
    const wrapper = mount(DbIndexSimulator, { props: { initialConfig } });
    expect(wrapper.find(id("db-tree")).findAll("li")).toHaveLength(expected.height);

    for (let level = 0; level < expected.height; level++) {
      await wrapper.find(id("db-step-btn")).trigger("click");
      const row = wrapper.find(id(`db-level-${level}`));
      expect(row.classes()).toContain("tree-level-current");
      expect(row.text()).toContain(`노드 #${num(expected.path[level]! + 1)}`);
      expect(wrapper.findAll(".tree-level-current")).toHaveLength(1);
    }

    await wrapper.find(id("db-finish-btn")).trigger("click");
    const [start, end] = expected.leaf_range!;
    expect(wrapper.find(id(`db-level-${expected.height - 1}`)).text()).toContain(
      `노드 #${num(start + 1)}~${num(end + 1)}`,
    );
    expect(wrapper.find(id("db-reads")).text()).toBe(`0 / ${num(expected.random_reads)}`);
  });

  it("실행이 끝난 뒤에만 인덱스를 반대로 바꾼 결과와 비교한다", async () => {
    const initialConfig = { index: "btree", query: "range", selectivity: 0.01 } as const;
    const opposite = run({ ...initialConfig, index: "none" });
    const wrapper = mount(DbIndexSimulator, { props: { initialConfig } });
    expect(wrapper.find(id("db-compare-summary")).exists()).toBe(false);

    await wrapper.find(id("db-finish-btn")).trigger("click");
    expect(wrapper.find(id("db-compare-pages_read-opposite")).text()).toBe(
      num(opposite.pages_read),
    );
    expect(wrapper.find(id("db-compare-relative_time-opposite")).text()).toBe(
      num(opposite.relative_time),
    );
    expect(wrapper.find(id("db-compare-summary")).text()).toContain("전체 스캔이 약 4배 빨라요");
  });

  it.each([0.0024, 0.0025])(
    "선택도 %s처럼 소요 시간 차이가 작으면 몇 배인지 대신 거의 같다고 알린다",
    async (selectivity) => {
      const initialConfig = { index: "btree", query: "range", selectivity } as const;
      const times = (["btree", "none"] as const).map(
        (index) => run({ ...initialConfig, index }).relative_time,
      );
      expect(Math.max(...times) / Math.min(...times)).toBeLessThan(1.1);

      const wrapper = mount(DbIndexSimulator, { props: { initialConfig } });
      await wrapper.find(id("db-finish-btn")).trigger("click");
      expect(wrapper.find(id("db-compare-summary")).text()).toBe(
        "두 방법의 소요 시간이 거의 같아요.",
      );
    },
  );

  it("장면이 바뀌어도 숫자 칸에 치던 글자를 지우지 않고, 입력을 마치면 반영한다", async () => {
    const wrapper = mount(DbIndexSimulator, { props: { initialConfig: { index: "none" } } });
    const input = wrapper.find<HTMLInputElement>(id("db-rows-input"));
    input.element.value = "500";
    await input.trigger("input");
    await wrapper.find(id("db-step-btn")).trigger("click");
    expect(input.element.value).toBe("500");

    input.element.value = "50000";
    await input.trigger("input");
    await input.trigger("change");
    expect(input.element.value).toBe("50000");
    expect(wrapper.vm.getSimulatorState()!.config.rows).toBe(50_000);

    // 슬라이더로 바꾼 값도 칸에 바로 보인다
    await wrapper.find(id("db-rows-slider")).setValue("0");
    expect(input.element.value).toBe("1000");
  });

  it("시뮬레이터 상태를 내보내고 같은 장면으로 되살린다", async () => {
    const initialConfig = {
      rows: 1_000_000,
      rows_per_page: 10,
      index: "btree",
      query: "range",
      selectivity: 0.3,
    } as const;
    const wrapper = mount(DbIndexSimulator, { props: { initialConfig, initialTick: 5 } });
    const state = wrapper.vm.getSimulatorState()!;
    expect(state).toEqual(toSimulatorState(run(initialConfig), 5));
    expect(isStateWithinByteLimit(state)).toBe(true);

    const restored = mount(DbIndexSimulator, {
      props: { initialConfig: state.config, initialTick: state.t },
    });
    expect(restored.find(id("db-pages-read")).text()).toBe(num(state.pages_read));

    // 프레임 수를 넘는 위치는 마지막 장면으로 맞춘다
    const clamped = mount(DbIndexSimulator, { props: { initialConfig: {}, initialTick: 9_999 } });
    expect(clamped.find(id("db-pages-read")).text()).toBe("1,000");
  });
});
