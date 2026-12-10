import { useLayoutEffect, useRef } from "react";
import { Link } from "react-router";

import aerialUrl from "@/assets/campus/aerial-v1.webp";
import { Panel } from "@/components/Panel";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { ApiError } from "@/lib/api";

import { BuildingPin } from "./BuildingPin";
import { MAP_SLOTS } from "./mapSlots";
import { useCampusMap } from "./useCampusMap";

/** 서비스 이름 미정 (handoff-checklist §7) — 정해지면 교체 */
const SERVICE_NAME = "CS 실험 캠퍼스";

/**
 * S10 캠퍼스 지도 (05-screens.md).
 * 조감도는 16:9를 유지한 채 화면을 덮는다. 세로 화면(모바일)에서는 좌우로 밀어서 본다.
 * 나중 PR: 연구원 단말기(T1) 오버레이, 접속자 수·캐릭터(WS campus), 골든벨 배너(/golden-bell/events)
 */
export default function ScreenS10() {
  const { data: buildings, isPending, isError, error, refetch, isRefetching } = useCampusMap();
  const scrollerRef = useRef<HTMLDivElement>(null);

  // 처음에는 지도 가운데를 보여준다
  useLayoutEffect(() => {
    const el = scrollerRef.current;
    if (!el) return;
    el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
    el.scrollTop = (el.scrollHeight - el.clientHeight) / 2;
  }, []);

  return (
    <div className="relative h-dvh overflow-hidden bg-base">
      <header className="absolute inset-x-0 top-0 z-10 flex h-16 items-center justify-between border-b border-panel-line bg-panel px-4 backdrop-blur-sm md:px-7">
        <h1 className="font-display text-lg font-bold tracking-wide md:text-xl">{SERVICE_NAME}</h1>
        {/* 접속자 수: WS campus(F-RT) 연결 후 표시 */}
        <Link
          to="/my-lab"
          className="inline-flex min-h-touch items-center rounded-panel-sm border border-panel-line px-4 text-sm hover:bg-card"
        >
          내 연구실
        </Link>
      </header>

      {/* 헤더를 먼저 둬서 Tab 순서가 헤더 → 핀이 되게 한다 */}
      <main
        ref={scrollerRef}
        className="h-full [scrollbar-width:none] overflow-auto"
        data-testid="campus-map-scroller"
      >
        <div
          className="relative aspect-video"
          style={{ width: "max(100vw, calc(100dvh * 16 / 9))" }}
        >
          <img
            src={aerialUrl}
            alt=""
            aria-hidden
            fetchPriority="high"
            draggable={false}
            className="absolute inset-0 size-full object-cover select-none"
          />
          {buildings?.map((b) => {
            const position = MAP_SLOTS[b.map_slot];
            return position ? <BuildingPin key={b.id} building={b} position={position} /> : null;
          })}
        </div>
      </main>

      {(isPending || isError || buildings?.length === 0) && (
        <div className="pointer-events-none absolute inset-0 grid place-items-center p-6">
          <Panel className="pointer-events-auto w-full max-w-sm p-0">
            {isPending && <LoadingState label="캠퍼스 지도를 불러오는 중" />}
            {isError && (
              <ErrorState
                title="지도를 불러오지 못했어요"
                description={error instanceof ApiError ? error.message : undefined}
                code={error instanceof ApiError ? error.code : undefined}
                traceId={error instanceof ApiError ? error.traceId : undefined}
                action={
                  <button
                    type="button"
                    onClick={() => void refetch()}
                    disabled={isRefetching}
                    className="mt-2 inline-flex min-h-touch items-center rounded-panel-sm border border-panel-line px-4 text-sm hover:bg-card disabled:opacity-50"
                  >
                    다시 시도
                  </button>
                }
              />
            )}
            {buildings?.length === 0 && (
              <EmptyState
                title="아직 문을 연 건물이 없어요"
                description="캠퍼스를 짓는 중이에요. 잠시 후 다시 와 주세요."
              />
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
