import { type CSSProperties, useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

import type { Schemas } from "@/lib/api";

import { buildingTarget } from "./buildingTarget";

type Building = Schemas["Building"];

const STATUS_LABEL: Partial<Record<Building["status"], string>> = {
  construction: "공사 중",
  planned: "예정 부지",
};

interface BuildingPinProps {
  building: Building;
  position: { x: number; y: number };
}

/**
 * 지도 위 건물 핀 (07-design-guide.md §1).
 * 테두리 = 건물 대표 색(buildings.color). 운영 = 실선, 공사·예정 = 점선 + 낮은 위계.
 */
export function BuildingPin({ building, position }: BuildingPinProps) {
  const target = buildingTarget(building);
  const statusLabel = STATUS_LABEL[building.status];
  const isOpen = building.status === "open";
  const noticeId = useId();
  const [showNotice, setShowNotice] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // 탭해도 포커스가 안 가는 Safari·iOS에서도 바깥을 누르거나 Esc로 닫히게
  useEffect(() => {
    if (!showNotice) return;
    const onPointerDown = (e: PointerEvent) => {
      if (!wrapperRef.current?.contains(e.target as Node)) setShowNotice(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowNotice(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [showNotice]);

  const style = {
    left: `${position.x}%`,
    top: `${position.y}%`,
    "--pin-color": building.color,
  } as CSSProperties;

  const body = (
    <>
      <span className={isOpen ? "text-[15px] font-bold" : "text-sm font-medium"}>
        {building.name}
      </span>
      {statusLabel && <span className="text-xs text-ink">{statusLabel}</span>}
    </>
  );

  const pinClass = [
    "flex min-h-touch flex-col justify-center gap-0.5 rounded-panel-sm px-3 py-1.5 text-left whitespace-nowrap",
    "border border-(--pin-color) bg-panel backdrop-blur-sm transition-transform hover:scale-105",
    isOpen ? "border-solid" : "border-dashed bg-panel-soft opacity-85",
  ].join(" ");

  return (
    <div
      ref={wrapperRef}
      className={`absolute -translate-x-1/2 -translate-y-1/2 ${showNotice ? "z-10" : ""}`}
      style={style}
      data-slot={building.map_slot}
      data-status={building.status}
    >
      {target.type === "link" ? (
        <Link to={target.to} className={pinClass}>
          {body}
        </Link>
      ) : (
        <>
          <button
            type="button"
            className={pinClass}
            aria-expanded={showNotice}
            aria-controls={noticeId}
            onClick={() => setShowNotice((v) => !v)}
            onBlur={() => setShowNotice(false)}
          >
            {body}
          </button>
          <p
            id={noticeId}
            role="status"
            hidden={!showNotice}
            className="absolute top-full left-1/2 mt-2 w-56 -translate-x-1/2 panel px-3 py-2 text-xs text-ink"
          >
            {target.message}
          </p>
        </>
      )}
    </div>
  );
}
