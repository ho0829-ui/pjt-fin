import { KST_TIME_FORMATTER } from "./kstTime";

const STORAGE_KEY = "s10-campus-time";

export type CampusTime = "day" | "night";

/** 한국 시각 06~18시는 낮, 그 밖은 밤 */
export function campusTimeAt(nowMs: number): CampusTime {
  const hour = Number(KST_TIME_FORMATTER.format(new Date(nowMs)).slice(0, 2));
  return hour >= 6 && hour < 18 ? "day" : "night";
}

/** 이 탭에서 직접 고른 값이 있으면 그것을, 없으면 지금 시각을 따른다. */
export function initialCampusTime(nowMs: number = Date.now()): CampusTime {
  try {
    const saved = window.sessionStorage.getItem(STORAGE_KEY);
    if (saved === "day" || saved === "night") return saved;
  } catch {
    // 저장소를 쓸 수 없으면 시각만 따른다.
  }
  return campusTimeAt(nowMs);
}

export function saveCampusTime(time: CampusTime): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, time);
  } catch {
    // 저장하지 못해도 화면은 바뀐다.
  }
}
