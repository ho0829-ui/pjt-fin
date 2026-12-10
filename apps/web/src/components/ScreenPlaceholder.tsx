import { SCREENS, type ScreenId } from "@/screens/registry";

import { Panel } from "./Panel";

const OWNER_NAME = { A: "최재호", B: "최기영" } as const;

/** 아직 구현되지 않은 화면. 담당자가 자기 화면 폴더에서 교체한다 */
export function ScreenPlaceholder({ id }: { id: ScreenId }) {
  const meta = SCREENS.find((s) => s.id === id);
  return (
    <main className="grid min-h-full place-items-center p-6">
      <Panel className="flex w-full max-w-md flex-col gap-2">
        <span className="font-mono text-sm text-ink-subtle">{id}</span>
        <h1 className="font-display text-2xl font-bold">{meta?.title ?? id}</h1>
        <p className="text-sm text-ink-muted">
          준비 중인 화면이에요 · 담당 {meta ? OWNER_NAME[meta.owner] : "-"}
        </p>
      </Panel>
    </main>
  );
}
