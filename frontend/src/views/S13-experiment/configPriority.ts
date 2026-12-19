import { isSimulatorTypeKey, SIMULATORS } from "@/simulators";
import type { PanelConfig } from "@/simulators/config.generated";

export interface ResolvedStartState {
  config: unknown;
  initialTick: number;
  initialPanelStep: number;
  source: "assignment" | "last_state" | "default";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function extractValidLastState(
  raw: unknown,
  expectedTypeKey: string,
): Record<string, unknown> | null {
  if (!isRecord(raw)) return null;
  if (raw.type !== expectedTypeKey) return null;
  return raw;
}

function normalizeConfigForType(typeKey: string, raw: unknown): unknown {
  if (isSimulatorTypeKey(typeKey)) {
    const partial = isRecord(raw) ? raw : {};
    return SIMULATORS[typeKey].withDefaults(partial as never);
  }
  if (typeKey === "panel") {
    if (isRecord(raw) && Array.isArray(raw.steps)) {
      return {
        steps: raw.steps.map((s) => (isRecord(s) ? { ...s } : s)),
      } as PanelConfig;
    }
    return { steps: [] } as PanelConfig;
  }
  return isRecord(raw) ? { ...raw } : raw;
}

/**
 * 시작 설정 우선순위: 과제 simulator_config > 저장된 last_state.config > 실험 기본 config.
 * 시뮬레이터 타입이면 항상 등록표의 withDefaults를 거쳐 부분 config를 안전하게 채운 복사본을 반환한다.
 */
export function resolveStartState(params: {
  typeKey: string;
  assignmentConfig: unknown;
  lastState: unknown;
  defaultConfig: unknown;
  useLastState: boolean;
}): ResolvedStartState {
  const { typeKey, assignmentConfig, lastState, defaultConfig, useLastState } = params;
  const validLastState = useLastState ? extractValidLastState(lastState, typeKey) : null;

  const tickFromState =
    validLastState && typeof validLastState.t === "number" && Number.isFinite(validLastState.t)
      ? Math.max(0, Math.trunc(validLastState.t))
      : 0;
  const stepFromState =
    validLastState &&
    typeof validLastState.step === "number" &&
    Number.isFinite(validLastState.step)
      ? Math.max(0, Math.trunc(validLastState.step))
      : 0;

  if (isRecord(assignmentConfig)) {
    return {
      config: normalizeConfigForType(typeKey, assignmentConfig),
      initialTick: 0,
      initialPanelStep: 0,
      source: "assignment",
    };
  }

  if (validLastState && isRecord(validLastState.config)) {
    return {
      config: normalizeConfigForType(typeKey, validLastState.config),
      initialTick: tickFromState,
      initialPanelStep: stepFromState,
      source: "last_state",
    };
  }

  return {
    config: normalizeConfigForType(typeKey, defaultConfig),
    initialTick: 0,
    initialPanelStep: 0,
    source: "default",
  };
}
