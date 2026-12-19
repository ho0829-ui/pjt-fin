import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { PanelConfig } from "@/simulators/config.generated";

import PanelSimulator from "./PanelSimulator.vue";

const sampleConfig: PanelConfig = {
  steps: [
    {
      title: "1단계: 요청 도착",
      body: "클라이언트가 **HTTP 요청**을 보냅니다.",
      image: "/images/step1.webp",
      caption: "요청 흐름도",
    },
    {
      title: "2단계: 응답 반환",
      body: "서버가 상태 코드 `200 OK`를 반환합니다.",
    },
    {
      title: "3단계: 정리",
      body: "연결을 재사용하거나 닫습니다.",
    },
  ],
};

describe("PanelSimulator", () => {
  it("이전·다음 버튼으로 카드를 넘기고 step 상태를 내보낸다", async () => {
    const wrapper = mount(PanelSimulator, {
      props: { config: sampleConfig },
    });

    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("1 / 3");
    expect(wrapper.find("[data-testid='panel-card-title']").text()).toBe("1단계: 요청 도착");
    expect(wrapper.find("[data-testid='panel-card-image']").attributes("alt")).toBe("요청 흐름도");
    expect(wrapper.find("[data-testid='panel-prev-btn']").attributes("disabled")).toBeDefined();

    await wrapper.find("[data-testid='panel-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("2 / 3");
    expect(wrapper.find("[data-testid='panel-card-title']").text()).toBe("2단계: 응답 반환");

    const emitted = wrapper.emitted("stateChange");
    expect(emitted).toBeDefined();
    expect(emitted![0]![0]).toEqual({
      type: "panel",
      config: sampleConfig,
      t: 0,
      step: 1,
    });

    await wrapper.find("[data-testid='panel-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("3 / 3");
    expect(wrapper.find("[data-testid='panel-next-btn']").attributes("disabled")).toBeDefined();

    await wrapper.find("[data-testid='panel-prev-btn']").trigger("click");
    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("2 / 3");
  });

  it("initialStep으로 이어하기 위치를 복원한다", () => {
    const wrapper = mount(PanelSimulator, {
      props: { config: sampleConfig, initialStep: 2 },
    });

    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("3 / 3");
    expect(wrapper.find("[data-testid='panel-card-title']").text()).toBe("3단계: 정리");
  });
});
