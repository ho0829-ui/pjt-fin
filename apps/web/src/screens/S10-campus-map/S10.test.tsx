import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";

import type { Schemas } from "@/lib/api";

import { buildingTarget } from "./buildingTarget";
import ScreenS10 from "./index";
import { MAP_SLOTS } from "./mapSlots";

type Building = Schemas["Building"];

// docs/openapi/core.yaml GET /api/v1/campus/map 예시와 같은 12개
const b = (
  id: number,
  slug: string,
  kind: Building["kind"],
  name: string,
  status: Building["status"],
  map_slot: string,
  module_key: string | null,
  color: string,
): Building => ({
  id,
  slug,
  kind,
  name,
  status,
  map_slot,
  module_key,
  color,
  theme: null,
  sort_order: id,
});

const BUILDINGS: Building[] = [
  b(1, "os", "lab", "운영체제 연구동", "open", "lab-1", null, "#F28C38"),
  b(2, "network", "lab", "네트워크 연구동", "open", "lab-2", null, "#3B8BEB"),
  b(3, "db", "lab", "데이터베이스 연구동", "open", "lab-3", null, "#2FB57A"),
  b(4, "ds", "lab", "자료구조 연구동", "open", "lab-4", null, "#9B6BE8"),
  b(5, "arch", "lab", "컴퓨터구조 연구동", "planned", "lab-5", null, "#788DA4"),
  b(6, "control-room", "facility", "관제실", "open", "facility-1", "control_room", "#22C7D6"),
  b(7, "hall", "facility", "대강당", "open", "facility-2", "golden_bell", "#FFC24B"),
  b(8, "my-lab", "facility", "내 연구실", "open", "facility-3", "my_lab", "#DDE6F0"),
  b(9, "library", "facility", "도서관", "open", "facility-4", "library", "#D8BC8E"),
  b(10, "lounge", "facility", "라운지", "open", "facility-5", "lounge", "#F07167"),
  b(11, "conference", "facility", "학회장", "open", "facility-6", "conference", "#DF67AD"),
  b(
    12,
    "interview-hall",
    "facility",
    "모의 면접장",
    "construction",
    "facility-7",
    "interview_hall",
    "#A69E92",
  ),
];

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function renderMap() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      { path: "/campus", element: <ScreenS10 /> },
      { path: "/campus/enter/:slug", element: <p>S11 진입</p> },
      { path: "/campus/sites/:slug", element: <p>S25 공사 부지</p> },
    ],
    { initialEntries: ["/campus"] },
  );
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("buildingTarget — 핀을 눌렀을 때 갈 곳", () => {
  it.each([
    ["os", "/campus/enter/os"],
    ["arch", "/campus/sites/arch"],
    ["interview-hall", "/campus/sites/interview-hall"],
    ["control-room", "/control-room"],
    ["my-lab", "/my-lab"],
    ["library", "/library"],
    ["lounge", "/lounge"],
    ["conference", "/conference"],
  ])("%s → %s", (slug, to) => {
    const building = BUILDINGS.find((x) => x.slug === slug)!;
    expect(buildingTarget(building)).toEqual({ type: "link", to });
  });

  it("대강당은 골든벨 회차 API 전까지 안내만 한다", () => {
    expect(buildingTarget(BUILDINGS[6]!).type).toBe("notice");
  });

  it("모든 슬롯에 좌표가 있다", () => {
    for (const x of BUILDINGS) expect(MAP_SLOTS[x.map_slot]).toBeDefined();
  });
});

describe("S10 캠퍼스 지도", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("건물 12개를 핀으로 그리고, 공사·예정 부지는 점선으로 표시한다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: BUILDINGS } })),
    );
    renderMap();

    expect(await screen.findByRole("link", { name: "운영체제 연구동" })).toHaveAttribute(
      "href",
      "/campus/enter/os",
    );
    const pins = document.querySelectorAll("[data-slot]");
    expect(pins).toHaveLength(12);

    const arch = document.querySelector('[data-slot="lab-5"]') as HTMLElement;
    expect(arch.dataset.status).toBe("planned");
    expect(within(arch).getByRole("link")).toHaveClass("border-dashed");
    expect(within(arch).getByText("예정 부지")).toBeInTheDocument();

    const os = document.querySelector('[data-slot="lab-1"]') as HTMLElement;
    expect(within(os).getByRole("link")).toHaveClass("border-solid");
  });

  it("연구동 핀을 누르면 S11로 간다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: BUILDINGS } })),
    );
    renderMap();

    await userEvent.click(await screen.findByRole("link", { name: "네트워크 연구동" }));
    expect(await screen.findByText("S11 진입")).toBeInTheDocument();
  });

  it("대강당 핀을 누르면 골든벨 준비 중 안내를 보여준다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: BUILDINGS } })),
    );
    renderMap();

    const hall = await screen.findByRole("button", { name: "대강당" });
    expect(hall).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(hall);
    expect(hall).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/골든벨 준비 중이에요/)).toBeVisible();
  });

  it("안내는 포커스와 상관없이 바깥을 누르거나 Esc로 닫힌다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: BUILDINGS } })),
    );
    renderMap();

    const hall = await screen.findByRole("button", { name: "대강당" });
    await userEvent.click(hall);
    // Safari·iOS처럼 버튼이 포커스를 받지 못한 경우
    hall.blur();
    fireEvent.click(hall);
    expect(hall).toHaveAttribute("aria-expanded", "true");
    fireEvent.pointerDown(document.body);
    expect(hall).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(hall);
    expect(hall).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(hall).toHaveAttribute("aria-expanded", "false");
  });

  it("Tab 순서는 헤더(내 연구실)가 핀보다 먼저다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: BUILDINGS } })),
    );
    renderMap();
    await screen.findByRole("button", { name: "대강당" });

    await userEvent.tab();
    const headerLink = within(screen.getByRole("banner")).getByRole("link", { name: "내 연구실" });
    expect(headerLink).toHaveFocus();
    expect(screen.getByRole("main")).toBeInTheDocument();
  });

  it("에러면 에러 코드와 다시 시도 버튼을 보여주고, 다시 시도하면 지도를 그린다", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        json(500, {
          error: {
            code: "INTERNAL_ERROR",
            message: "서버 오류예요.",
            details: {},
            trace_id: "t-1",
          },
        }),
      )
      .mockResolvedValueOnce(json(200, { data: { buildings: BUILDINGS } }));
    vi.stubGlobal("fetch", fetchMock);
    renderMap();

    expect(await screen.findByText("지도를 불러오지 못했어요")).toBeInTheDocument();
    expect(screen.getByText("INTERNAL_ERROR · t-1")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByRole("link", { name: "도서관" })).toBeInTheDocument();
    expect(screen.queryByText("지도를 불러오지 못했어요")).not.toBeInTheDocument();
  });

  it("서버에 닿지 못하면 NETWORK_ERROR로 보여준다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Promise.reject(new TypeError("fetch failed"))),
    );
    renderMap();

    expect(await screen.findByText("NETWORK_ERROR")).toBeInTheDocument();
  });

  it("건물이 없으면 빈 상태를 보여준다", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(200, { data: { buildings: [] } })),
    );
    renderMap();

    expect(await screen.findByText("아직 문을 연 건물이 없어요")).toBeInTheDocument();
  });
});
