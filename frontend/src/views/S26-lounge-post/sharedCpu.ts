import { type CpuSchedulerConfig, validateConfig, withDefaults } from "@/simulators/cpu_scheduler";

/** 글에 첨부한 CPU 실험의 설정. 글 안에서 돌릴 수 없는 첨부면 null */
export function sharedCpuConfig(raw: unknown): CpuSchedulerConfig | null {
  if (typeof raw !== "object" || raw === null) return null;
  const { type, config } = raw as Record<string, unknown>;
  if (type !== "cpu_scheduler" || typeof config !== "object" || config === null) return null;
  try {
    const full = withDefaults(config as Partial<CpuSchedulerConfig>);
    validateConfig(full);
    return full;
  } catch {
    return null;
  }
}
