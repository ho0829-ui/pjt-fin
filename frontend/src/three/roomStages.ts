import * as THREE from "three";

import type { RoomStage } from "./roomStageData";

export interface RoomStages {
  /** 바로 그 단계로 맞춘다. */
  jumpTo(stage: number): void;
  /** 새로 들어올 것을 nowMs부터 하나씩 들여온다. */
  setStage(stage: number, nowMs: number): void;
  update(nowMs: number): void;
}

const ENTER_MS = 650;
const STAGGER_MS = 260;

/** 살짝 커졌다가 제자리로 돌아온다. */
function easeOutBack(t: number): number {
  const c = 1.4;
  return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2;
}

/**
 * 방의 물건을 단계대로 들여온다. n번째 단계의 물건은 모델에서 `STAGE{n}_*`이거나
 * 단계 목록에 이름이 적힌 `INT_*` 물체다. 원점이 바닥에 닿아 있어 크기를 키우면 바닥에서 솟아오른다.
 * keepObject는 이 실험을 맡은 물체라 처음부터 보여 준다.
 */
export function createRoomStages(
  model: THREE.Object3D,
  stages: readonly RoomStage[],
  options: {
    keepObject?: THREE.Object3D | null;
    reducedMotion: boolean;
    /** 단계별 그림자의 짙기. applyRoomShadows가 돌려준 배열이다. */
    shadowAmounts?: number[] | null;
  },
): RoomStages {
  const pieces = stages.map(({ nodes = [] }, stage) =>
    model.children
      .filter(
        (child) =>
          child !== options.keepObject &&
          (child.name.startsWith(`STAGE${stage + 1}_`) ||
            (child.name.startsWith("INT_") && nodes.some((name) => child.name.endsWith(name)))),
      )
      .map((object) => ({ object, scale: object.scale.clone() })),
  );

  let current = stages.length;
  let queue: { stage: number; startsAt: number }[] = [];

  /** amount: 0이면 없음, 1이면 다 들어옴 */
  function apply(stage: number, amount: number): void {
    const own = pieces[stage]!;
    const size = amount >= 1 ? 1 : Math.max(0.001, easeOutBack(amount));
    for (const { object, scale } of own) {
      object.visible = amount > 0;
      object.scale.copy(scale).multiplyScalar(size);
    }
    // 처음부터 있는 물체뿐인 단계는 그림자도 처음부터 있다.
    if (options.shadowAmounts) options.shadowAmounts[stage] = own.length === 0 ? 1 : amount;
  }

  function jumpTo(stage: number): void {
    current = stage;
    queue = [];
    pieces.forEach((_, i) => apply(i, i < stage ? 1 : 0));
  }

  return {
    jumpTo,
    setStage(stage, nowMs) {
      if (options.reducedMotion || stage < current) {
        jumpTo(stage);
        return;
      }
      for (; current < stage; current += 1) {
        const last = queue.at(-1);
        const startsAt = Math.max(nowMs, last ? last.startsAt + STAGGER_MS : 0);
        queue.push({ stage: current, startsAt });
      }
    },
    update(nowMs) {
      queue = queue.filter(({ stage, startsAt }) => {
        if (nowMs < startsAt) return true;
        const amount = Math.min(1, (nowMs - startsAt) / ENTER_MS);
        apply(stage, amount);
        return amount < 1;
      });
    },
  };
}
