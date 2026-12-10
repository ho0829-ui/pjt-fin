import { render, screen } from "@testing-library/react";

import { ErrorState } from "./ErrorState";

describe("ErrorState", () => {
  it("에러 코드와 trace_id를 함께 작게 보여준다", () => {
    render(<ErrorState code="NOT_FOUND" traceId="tr_abc123" />);
    expect(screen.getByText("NOT_FOUND · tr_abc123")).toBeInTheDocument();
  });

  it("둘 다 없으면 코드 줄을 그리지 않는다", () => {
    render(<ErrorState />);
    expect(screen.getByRole("alert").querySelector(".font-mono")).toBeNull();
  });
});
