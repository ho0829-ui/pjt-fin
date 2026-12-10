import { isRouteErrorResponse, Link, useRouteError } from "react-router";

import { Panel } from "@/components/Panel";

/**
 * E01 404·에러.
 * - 경로가 없을 때("*" 라우트): 404
 * - 화면이 렌더 중 실패했을 때: 라우터의 errorElement로 같은 화면을 보여준다
 */
export default function ScreenE01() {
  const error = useRouteError();
  const notFound = error == null || (isRouteErrorResponse(error) && error.status === 404);

  return (
    <main className="grid min-h-full place-items-center p-6">
      <Panel role="alert" className="flex w-full max-w-md flex-col gap-3">
        <span className="font-mono text-sm text-ink-subtle">{notFound ? "404" : "ERROR"}</span>
        <h1 className="font-display text-2xl font-bold">
          {notFound ? "찾을 수 없는 곳이에요" : "문제가 생겼어요"}
        </h1>
        <p className="text-sm text-ink-muted">
          {notFound
            ? "주소가 바뀌었거나 아직 지어지지 않은 건물이에요."
            : "잠시 후 다시 시도해 주세요. 계속되면 새로고침해 주세요."}
        </p>
        <Link
          to="/campus"
          className="inline-flex min-h-touch items-center self-start rounded-panel-sm border border-panel-line px-4 text-sm hover:bg-card"
        >
          캠퍼스 지도로
        </Link>
      </Panel>
    </main>
  );
}
