import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import { experimentPicture, hasExperimentPicture } from "./experimentPictures";
import LabExperimentSummary from "./LabExperimentSummary.vue";

const EXPERIMENT = {
  id: 1,
  slug: "dns-and-caching",
  title: "DNS 질의와 캐싱",
  type_key: "panel",
  is_flagship: false,
  difficulty: 3,
  sort_order: 1,
  concepts: [{ id: 1, slug: "dns", name: "DNS 이름 해석" }],
} as unknown as BuildingExperimentItem;

describe("실험 요약", () => {
  it("난이도를 막대와 글자로 함께 알리고, 끝낸 실험은 점수를 보인다", () => {
    const wrapper = mount(LabExperimentSummary, {
      props: {
        experiment: EXPERIMENT,
        progress: { status: "completed", best_score: 80 } as MyProgressItem,
        showProgress: true,
        concepts: true,
      },
    });
    expect(wrapper.findAll(".is-on")).toHaveLength(3);
    expect(wrapper.text()).toContain("난이도 3 · 심화");
    expect(wrapper.text()).toContain("완료 · 80점");
    expect(wrapper.text()).toContain("DNS 이름 해석");
    expect(wrapper.text()).not.toContain("대표 실험");
  });

  it("로그인하지 않았으면 진행 상태를 숨긴다", () => {
    const wrapper = mount(LabExperimentSummary, {
      props: { experiment: EXPERIMENT, showProgress: false },
    });
    expect(wrapper.text()).not.toContain("시작 전");
  });

  it("그림이 없는 새 실험도 기본 그림을 보인다", () => {
    expect(hasExperimentPicture("dns-and-caching")).toBe(true);
    expect(hasExperimentPicture("brand-new")).toBe(false);
    expect(experimentPicture("brand-new").line).not.toBe("");
  });
});
