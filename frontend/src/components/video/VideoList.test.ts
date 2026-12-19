import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as conceptsApi from "@/api/concepts";
import { ApiError } from "@/api/errors";

import VideoList from "./VideoList.vue";

vi.mock("@/api/concepts", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/concepts")>();
  return {
    ...actual,
    getConceptVideos: vi.fn(),
  };
});

describe("VideoList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("개념이 3개를 초과하면 앞 3개만 요청하고, 중복·잘못된 youtube_id를 거르며 최대 3개만 표시한다", async () => {
    vi.mocked(conceptsApi.getConceptVideos).mockImplementation(async (slug) => {
      if (slug === "c1") {
        return [
          { youtube_id: "dQw4w9WgXcQ", title: "강의 1", channel: "채널 A" },
          { youtube_id: "bad/../id!!", title: "주입 시도", channel: "악성" },
          { youtube_id: "short123", title: "짧은 ID", channel: "오류" },
        ];
      }
      if (slug === "c2") {
        return [
          { youtube_id: "dQw4w9WgXcQ", title: "중복 강의 1", channel: "채널 A" },
          { youtube_id: "abcDEF_1234", title: "강의 2", channel: "채널 B" },
        ];
      }
      if (slug === "c3") {
        return [
          { youtube_id: "xyz987-6543", title: "강의 3", channel: "채널 C" },
          { youtube_id: "extra123456", title: "초과 강의 4", channel: "채널 D" },
        ];
      }
      return [{ youtube_id: "shouldNotBe", title: "4번째 개념", channel: "채널 E" }];
    });

    const wrapper = mount(VideoList, {
      props: {
        concepts: [
          { slug: "c1", name: "개념 1" },
          { slug: "c2", name: "개념 2" },
          { slug: "c3", name: "개념 3" },
          { slug: "c4", name: "개념 4" },
        ],
      },
    });
    await flushPromises();

    expect(conceptsApi.getConceptVideos).toHaveBeenCalledTimes(3);
    expect(conceptsApi.getConceptVideos).toHaveBeenCalledWith("c1");
    expect(conceptsApi.getConceptVideos).toHaveBeenCalledWith("c2");
    expect(conceptsApi.getConceptVideos).toHaveBeenCalledWith("c3");
    expect(conceptsApi.getConceptVideos).not.toHaveBeenCalledWith("c4");

    const titles = wrapper.findAll("[data-testid='video-title']").map((el) => el.text());
    expect(titles).toEqual(["강의 1", "강의 2", "강의 3"]);
    expect(wrapper.text()).not.toContain("주입 시도");
    expect(wrapper.text()).not.toContain("초과 강의 4");
  });

  it("클릭 전에는 iframe이 없고 썸네일만 보이며, 재생 클릭 시 youtube-nocookie iframe으로 전환한다", async () => {
    vi.mocked(conceptsApi.getConceptVideos).mockResolvedValue([
      { youtube_id: "abcDEF_1234", title: "CPU 스케줄링 강의", channel: "CS 채널" },
    ]);

    const wrapper = mount(VideoList, {
      props: { concepts: [{ slug: "cpu-scheduling", name: "CPU 스케줄링" }] },
    });
    await flushPromises();

    expect(wrapper.find("iframe").exists()).toBe(false);
    const playBtn = wrapper.find("[data-testid='video-play-abcDEF_1234']");
    expect(playBtn.classes()).not.toContain("position-relative");
    const img = wrapper.find("img");
    expect(img.attributes("src")).toBe("https://i.ytimg.com/vi/abcDEF_1234/hqdefault.jpg");
    expect(img.attributes("loading")).toBe("lazy");

    await playBtn.trigger("click");

    const iframe = wrapper.find("[data-testid='video-iframe-abcDEF_1234']");
    expect(iframe.exists()).toBe(true);
    expect(iframe.attributes("src")).toBe(
      "https://www.youtube-nocookie.com/embed/abcDEF_1234?autoplay=1",
    );
    expect(iframe.attributes("title")).toBe("CPU 스케줄링 강의");
    expect(iframe.attributes("referrerpolicy")).toBe("strict-origin-when-cross-origin");
  });

  it("영상이 0개이면 영역 자체를 숨긴다", async () => {
    vi.mocked(conceptsApi.getConceptVideos).mockResolvedValue([]);

    const wrapper = mount(VideoList, {
      props: { concepts: [{ slug: "cpu-scheduling", name: "CPU 스케줄링" }] },
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='video-list']").exists()).toBe(false);
  });

  it("모든 요청이 실패하면 작은 재시도 영역을 보여 주고 다시 시도로 복구한다", async () => {
    vi.mocked(conceptsApi.getConceptVideos)
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "오류" }))
      .mockResolvedValueOnce([{ youtube_id: "abcDEF_1234", title: "복구 강의", channel: "채널" }]);

    const wrapper = mount(VideoList, {
      props: { concepts: [{ slug: "cpu-scheduling", name: "CPU 스케줄링" }] },
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='video-error']").exists()).toBe(true);
    await wrapper.find("[data-testid='video-retry-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='video-error']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='video-title']").text()).toBe("복구 강의");
  });

  it("11자 뒤에 꼬리가 붙은 youtube_id는 버린다 (V3)", async () => {
    vi.mocked(conceptsApi.getConceptVideos).mockResolvedValue([
      { youtube_id: "abcDEF_1234&x=1", title: "꼬리 붙은 ID", channel: "악성" },
      { youtube_id: "validID_123", title: "정상 강의", channel: "정상 채널" },
    ]);

    const wrapper = mount(VideoList, {
      props: { concepts: [{ slug: "c1", name: "개념 1" }] },
    });
    await flushPromises();

    expect(wrapper.findAll("[data-testid='video-title']").map((el) => el.text())).toEqual([
      "정상 강의",
    ]);
    expect(wrapper.text()).not.toContain("꼬리 붙은 ID");
  });

  it("일부 개념 요청만 실패하면 성공한 영상만 표시하고 에러 상자는 숨긴다 (V6)", async () => {
    vi.mocked(conceptsApi.getConceptVideos).mockImplementation(async (slug) => {
      if (slug === "c-fail") {
        throw new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "실패" });
      }
      return [{ youtube_id: "abcDEF_1234", title: "성공한 개념 강의", channel: "CS 채널" }];
    });

    const wrapper = mount(VideoList, {
      props: {
        concepts: [
          { slug: "c-fail", name: "실패 개념" },
          { slug: "c-ok", name: "성공 개념" },
        ],
      },
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='video-error']").exists()).toBe(false);
    expect(wrapper.findAll("[data-testid='video-title']").map((el) => el.text())).toEqual([
      "성공한 개념 강의",
    ]);
  });
});
