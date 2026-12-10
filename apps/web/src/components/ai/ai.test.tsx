import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";

import { AiAccessNotice, AiBudgetExceeded, AiModeBadge, aiStateForCode } from ".";

const inRouter = (ui: React.ReactElement) =>
  render(<RouterProvider router={createMemoryRouter([{ path: "/", element: ui }])} />);

describe("aiStateForCode", () => {
  it.each([
    ["AI_BUDGET_EXCEEDED", { kind: "budget_exceeded" }],
    ["EMAIL_NOT_VERIFIED", { kind: "access", reason: "email_not_verified" }],
    ["GUEST_NOT_ALLOWED", { kind: "access", reason: "guest" }],
    ["AUTH_REQUIRED", { kind: "access", reason: "anonymous" }],
    ["AI_UNAVAILABLE", { kind: "error", code: "AI_UNAVAILABLE" }],
    ["RATE_LIMITED", { kind: "error", code: "RATE_LIMITED" }],
    ["NETWORK_ERROR", { kind: "error", code: "NETWORK_ERROR" }],
  ])("%s → %o", (code, expected) => {
    expect(aiStateForCode(code)).toEqual(expected);
  });
});

describe("AiModeBadge", () => {
  it("mock이면 '목업 응답' 배지를 보여준다", () => {
    render(<AiModeBadge mode="mock" />);
    expect(screen.getByText("목업 응답")).toBeInTheDocument();
  });

  it("live면 아무것도 그리지 않는다", () => {
    const { container } = render(<AiModeBadge mode="live" />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("AiBudgetExceeded", () => {
  it("fallback_hint가 있으면 정적 힌트를 보여준다", () => {
    render(
      <AiBudgetExceeded
        hint="P1이 혼자 먼저 도착했을 때를 떠올려 봐요."
        action={<button>힌트 보기</button>}
      />,
    );
    expect(screen.getByText("오늘 AI 사용 한도에 도달했어요")).toBeInTheDocument();
    expect(screen.getByText("P1이 혼자 먼저 도착했을 때를 떠올려 봐요.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "힌트 보기" })).not.toBeInTheDocument();
  });

  it("힌트가 없으면 단계별 힌트 안내와 버튼을 보여준다", () => {
    render(<AiBudgetExceeded hint={null} action={<button>힌트 보기</button>} />);
    expect(screen.getByText(/단계별 힌트를 이용해 주세요/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "힌트 보기" })).toBeInTheDocument();
  });
});

describe("AiAccessNotice", () => {
  it("미인증: 재발송 버튼이 보내는 중 → 보냈어요로 바뀌고 다시 누를 수 없다", async () => {
    let finish: () => void = () => {};
    const onResend = vi.fn(() => new Promise<void>((r) => (finish = r)));
    inRouter(<AiAccessNotice reason="email_not_verified" onResend={onResend} />);

    await userEvent.click(screen.getByRole("button", { name: "인증 메일 다시 받기" }));
    expect(screen.getByRole("button", { name: "보내는 중…" })).toBeDisabled();
    finish();
    expect(await screen.findByRole("button", { name: "인증 메일을 보냈어요" })).toBeDisabled();
    expect(onResend).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/메일함을 확인해 주세요/)).toHaveAttribute("aria-live", "polite");
    // 버튼은 live region 밖에 있다 (문구가 바뀔 때 안내 전체가 다시 읽히지 않게)
    expect(screen.getByRole("button").closest("[aria-live],[role=status],[role=alert]")).toBeNull();
  });

  it("미인증: 재발송이 실패하면 안내하고 다시 누를 수 있다", async () => {
    const onResend = vi.fn().mockRejectedValue(new Error("x"));
    inRouter(<AiAccessNotice reason="email_not_verified" onResend={onResend} />);

    await userEvent.click(screen.getByRole("button", { name: "인증 메일 다시 받기" }));
    expect(await screen.findByText(/메일을 보내지 못했어요/)).toHaveAttribute(
      "aria-live",
      "polite",
    );
    expect(screen.getByRole("button", { name: "인증 메일 다시 받기" })).toBeEnabled();
  });

  it.each(["guest", "anonymous"] as const)("%s: 로그인 링크를 보여준다", (reason) => {
    inRouter(<AiAccessNotice reason={reason} />);
    expect(screen.getByRole("link", { name: "로그인" })).toHaveAttribute("href", "/login");
  });
});
