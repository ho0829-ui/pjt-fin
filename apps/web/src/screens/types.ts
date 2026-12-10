import type { ComponentType } from "react";

/** A = 최재호, B = 최기영 (docs/ownership.md) */
export type ScreenOwner = "A" | "B";

export interface ScreenMeta {
  /** 화면 ID (docs/spec/05-screens.md) */
  id: string;
  title: string;
  /** React Router 경로. "*" = 일치하는 경로가 없을 때 */
  path: string;
  owner: ScreenOwner;
  load: () => Promise<{ default: ComponentType }>;
}
