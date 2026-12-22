import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { SIMULATORS } from "@/simulators";
import { isStateWithinByteLimit } from "@/simulators/simulatorState";

import { addKey, describeFrame, parseKey, probedCells, randomKeys } from "./hashTableHelpers";
import HashTableSimulator from "./HashTableSimulator.vue";

const { run, toSimulatorState, withDefaults } = SIMULATORS.hash_table;
const id = (name: string) => `[data-testid='${name}']`;

function bucketKeys(wrapper: ReturnType<typeof mount>, index: number): string[] {
  return wrapper
    .find(id(`ht-bucket-${index}`))
    .findAll(".key-chip")
    .map((chip) => chip.text());
}

describe("hashTableHelpers", () => {
  it("정수 모양은 숫자로, 나머지는 문자열로 읽는다", () => {
    expect(parseKey(" 42 ")).toBe(42);
    expect(parseKey("-7")).toBe(-7);
    expect(parseKey("서랍1")).toBe("서랍1");
    expect(parseKey("1.5")).toBe("1.5");
  });

  it("빈 값·11자 문자열·중복·65번째 키를 거부한다", () => {
    const config = withDefaults({ keys: [1, 2] });
    expect(addKey(config, "  ")).toHaveProperty("error");
    expect(addKey(config, "a".repeat(10))).toEqual({ keys: [1, 2, "a".repeat(10)] });
    expect(addKey(config, "a".repeat(11))).toHaveProperty("error");
    expect(addKey(config, "2")).toEqual({ error: "키 중복: 2" });
    const full = withDefaults({ keys: Array.from({ length: 64 }, (_, i) => i) });
    expect(addKey(full, "100")).toEqual({ error: "키는 0~64개" });
  });

  it("무작위 키는 서로 다른 1~99 정수다", () => {
    const keys = randomKeys();
    expect(new Set(keys).size).toBe(10);
    expect(keys.every((k) => Number.isInteger(k) && k >= 1 && k <= 99)).toBe(true);
    expect(new Set(randomKeys(10, () => 0.999999)).size).toBe(10);
  });

  it("선형 탐사 설명에 이동한 칸 수가 나온다", () => {
    const result = run({ collision: "linear_probing", keys: [7, 15, 23] });
    expect(describeFrame(result, 3)).toBe("키 23 → 사물함 7번, 충돌, 2칸 이동해 1번에 넣음.");
    expect(probedCells(result.steps[2]!)).toEqual([7, 0, 1]);
  });
});

describe("HashTableSimulator", () => {
  it("키를 추가·삭제하고 잘못된 키는 이유를 보여 준다", async () => {
    const wrapper = mount(HashTableSimulator);
    await wrapper.find(id("ht-key-input")).setValue("33");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.find(id("ht-key-error")).text()).toContain("중복");

    await wrapper.find(id("ht-key-input")).setValue("책");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.find(id("ht-key-error")).text()).toBe("");
    expect(wrapper.vm.getSimulatorState()!.config.keys).toEqual([12, 7, 33, 21, 5, "책"]);

    await wrapper.find("[aria-label='키 12 삭제']").trigger("click");
    expect(wrapper.vm.getSimulatorState()!.config.keys).toEqual([7, 33, 21, 5, "책"]);
  });

  it("범위 밖 설정이나 키가 없는 설정에서는 실행할 수 없다", async () => {
    const wrapper = mount(HashTableSimulator);
    await wrapper.find(id("ht-capacity-input")).setValue("3");
    expect(wrapper.find(id("ht-config-error")).text()).toContain("4~64");
    expect(wrapper.find(id("ht-play-btn")).attributes("disabled")).toBeDefined();

    const empty = mount(HashTableSimulator, { props: { initialConfig: { keys: [] } } });
    expect(empty.find(id("ht-play-btn")).attributes("disabled")).toBeDefined();
    expect(empty.find(id("ht-description")).text()).toContain("키를 추가해");
  });

  it("한 단계마다 해시 기계와 계기판이 엔진 프레임과 같다", async () => {
    const expected = run();
    const wrapper = mount(HashTableSimulator);
    for (const frame of expected.frames.slice(1)) {
      await wrapper.find(id("ht-step-btn")).trigger("click");
      const machine = wrapper.find(id("ht-machine")).text();
      expect(machine).toContain(String(frame.last!.key));
      expect(machine).toContain(`사물함 ${frame.last!.home}번`);
      // 배지 자리는 늘 있고 충돌일 때만 보인다
      expect(wrapper.find(id("ht-collision-badge")).classes("invisible")).toBe(
        !frame.last!.collided,
      );
      expect(wrapper.find(id("ht-collisions")).text()).toBe(`${frame.collisions}회`);
      expect(wrapper.find(id("ht-pending-count")).text()).toBe(`${frame.pending_keys.length}개`);
    }
    expect(wrapper.find(id("ht-avg-probe")).text()).toBe(expected.avg_probe.toFixed(2));
    expect(wrapper.find(id("ht-load-factor")).text()).toBe(expected.load_factor.toFixed(2));
    // 체이닝: 21과 5가 5번 칸에 넣은 순서대로 쌓인다
    expect(bucketKeys(wrapper, 5)).toEqual(["21", "5"]);
  });

  it("선형 탐사는 확인한 칸에 순서를 표시하고 빈칸에 넣는다", async () => {
    const wrapper = mount(HashTableSimulator, {
      props: { initialConfig: { collision: "linear_probing" } },
    });
    await wrapper.find(id("ht-finish-btn")).trigger("click");
    expect(bucketKeys(wrapper, 5)).toEqual(["21"]);
    expect(bucketKeys(wrapper, 6)).toEqual(["5"]);
    expect(wrapper.find(id("ht-bucket-5")).text()).toContain("1번째 확인");
    expect(wrapper.find(id("ht-bucket-6")).text()).toContain("2번째 확인");
  });

  it("리해시하면 벽이 2배가 되고 끝 배치가 엔진과 같다", async () => {
    const initialConfig = { keys: [12, 7, 33, 21, 5, 18, 40, 3] };
    const expected = run(initialConfig);
    const wrapper = mount(HashTableSimulator, { props: { initialConfig, initialTick: 6 } });
    expect(wrapper.find(id("ht-wall")).findAll("li")).toHaveLength(8);
    // 안내 자리는 미리 비워 두어 리해시 때 화면이 밀리지 않는다
    expect(wrapper.find(id("ht-rehash-note")).classes()).toContain("invisible");
    expect(wrapper.find(id("ht-rehash-note")).text()).toBe("");

    await wrapper.find(id("ht-step-btn")).trigger("click");
    expect(wrapper.find(id("ht-wall")).findAll("li")).toHaveLength(16);
    expect(wrapper.find(id("ht-rehash-note")).text()).toContain("8칸 → 16칸");
    expect(wrapper.find(id("ht-rehash-note")).classes()).not.toContain("invisible");
    // 옛 벽 기준의 칸 번호를 새 벽에 표시하지 않는다
    expect(wrapper.findAll(".locker-home")).toHaveLength(0);

    await wrapper.find(id("ht-finish-btn")).trigger("click");
    expected.buckets.forEach((bucket, i) => {
      expect(bucketKeys(wrapper, i)).toEqual(bucket.map(String));
    });
    expect(wrapper.find(id("ht-rehashes")).text()).toBe("1회");
  });

  it("끝까지 넣으면 규칙을 바꾼 결과와 비교한다", async () => {
    const initialConfig = {
      hash: "multiplicative",
      keys: [8, 16, 24, 32, 40, 48],
    } as const;
    const config = { hash: initialConfig.hash, keys: [...initialConfig.keys] };
    const wrapper = mount(HashTableSimulator, { props: { initialConfig: config } });
    expect(wrapper.find(id("ht-compare-current")).exists()).toBe(false);
    await wrapper.find(id("ht-finish-btn")).trigger("click");

    const bad = run({ ...config, hash: "bad" });
    const linear = run({ ...config, collision: "linear_probing" });
    expect(wrapper.find(id("ht-compare-bad")).text()).toContain(`${bad.collisions}회`);
    expect(wrapper.find(id("ht-compare-bad")).text()).toContain(bad.avg_probe.toFixed(2));
    expect(wrapper.find(id("ht-compare-collision")).text()).toContain(linear.avg_probe.toFixed(2));
  });

  it.each([
    ["ht-capacity-input", "1"],
    ["ht-load-input", "0."],
  ])("장면이 바뀌어도 %s에 치던 글자를 지우지 않는다", async (testId, typed) => {
    const wrapper = mount(HashTableSimulator);
    const input = wrapper.find<HTMLInputElement>(id(testId));
    input.element.value = typed;
    const shown = input.element.value;
    await input.trigger("input");
    await wrapper.find(id("ht-step-btn")).trigger("click");
    expect(input.element.value).toBe(shown);
  });

  it("시뮬레이터 상태를 내보내고 같은 장면으로 되살린다", () => {
    const initialConfig = {
      capacity: 64,
      keys: Array.from({ length: 64 }, (_, i) => `키값키값키값${String(i).padStart(4, "0")}`),
    };
    const wrapper = mount(HashTableSimulator, { props: { initialConfig, initialTick: 40 } });
    const state = wrapper.vm.getSimulatorState()!;
    expect(state).toEqual(toSimulatorState(run(initialConfig), 40));
    expect(isStateWithinByteLimit(state)).toBe(true);

    const restored = mount(HashTableSimulator, {
      props: { initialConfig: state.config, initialTick: state.t },
    });
    expect(restored.find(id("ht-pending-count")).text()).toBe("24개");
  });
});
