import { Link } from "react-router";

import { AiBudgetExceeded } from "@/components/ai";
import { Panel } from "@/components/Panel";

/** E02 AI 예산 초과 — 조교 화면 밖에서 이 상태로 보내야 할 때의 전체 화면 (06-ai.md §4) */
export default function ScreenE02() {
  return (
    <main className="grid min-h-full place-items-center p-6">
      <Panel className="flex w-full max-w-md flex-col gap-2">
        <span className="font-mono text-sm text-ink-subtle">AI_BUDGET_EXCEEDED</span>
        <AiBudgetExceeded
          className="p-0"
          titleAs="h1"
          action={
            <Link
              to="/campus"
              className="inline-flex min-h-touch items-center rounded-panel-sm border border-panel-line px-4 text-sm hover:bg-card"
            >
              캠퍼스 지도로
            </Link>
          }
        />
      </Panel>
    </main>
  );
}
