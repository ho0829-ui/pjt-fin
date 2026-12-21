/**
 * S10 KST 시각 포맷터. 배너와 대강당 안내가 같은 옵션(`hourCycle: "h23"`, 자정 = 00:00)을 쓴다.
 * 브라우저 시간대와 무관하게 항상 `Asia/Seoul`로 표시한다.
 */
const KST_TIME_OPTIONS = {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
} as const satisfies Intl.DateTimeFormatOptions;

export const KST_TIME_FORMATTER = new Intl.DateTimeFormat("ko-KR", KST_TIME_OPTIONS);

export const KST_DATETIME_FORMATTER = new Intl.DateTimeFormat("ko-KR", {
  ...KST_TIME_OPTIONS,
  month: "numeric",
  day: "numeric",
});
