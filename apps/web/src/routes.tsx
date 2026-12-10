import type { RouteObject } from "react-router";

import { RootLayout } from "@/app/RootLayout";
import { LoadingState } from "@/components/states";
import ScreenE01 from "@/screens/E01-not-found";
import { SCREENS } from "@/screens/registry";

/**
 * 모든 화면 ID를 미리 등록한다 (docs/spec/09-conventions.md).
 * 화면 추가·경로 변경은 이 파일(최기영)에서만 — 각 담당자는 src/screens/<ID>-<이름>/ 만 수정한다.
 * 화면은 처음 들어갈 때 불러온다 (코드 분할).
 */
export const routes: RouteObject[] = [
  {
    element: <RootLayout />,
    errorElement: <ScreenE01 />,
    HydrateFallback: () => <LoadingState />,
    children: SCREENS.map(({ id, path, load }) =>
      // E01은 에러 경계로도 쓰여서 처음부터 번들에 들어 있다 → 지연 로딩하지 않는다
      id === "E01"
        ? { path, Component: ScreenE01 }
        : { path, lazy: async () => ({ Component: (await load()).default }) },
    ),
  },
];
