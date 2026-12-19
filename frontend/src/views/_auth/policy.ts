/**
 * 04-api.md §1 인증 입력 규칙 (클라이언트 사전 안내용).
 * 서버 검증이 최종 기준이며, 서버 fieldErrors는 항상 그대로 표시한다.
 */

const ASCII_ONLY_RE = /^[\x21-\x7e]+$/;
const BASIC_EMAIL_RE = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$/;
const CONTROL_OR_FORMAT_RE = /[\p{Cc}\p{Cf}]/u;
const NICKNAME_ALLOWED_RE = /^[가-힣A-Za-z0-9_]+$/;
const HAS_LETTER_RE = /[A-Za-z]/;
const HAS_DIGIT_RE = /[0-9]/;
const HAS_UPPER_RE = /[A-Z]/;
const HAS_LOWER_RE = /[a-z]/;
const HAS_SYMBOL_RE = /[^A-Za-z0-9]/;

export type PasswordStrengthLevel = "weak" | "medium" | "strong";

export interface PasswordStrength {
  level: PasswordStrengthLevel;
  label: "약함" | "보통" | "강함";
  percent: number;
  hint: string | null;
}

export function validateEmail(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return "이메일을 입력해 주세요.";
  }
  if (!ASCII_ONLY_RE.test(trimmed)) {
    return "이메일은 영문·숫자와 기본 기호만 사용할 수 있어요.";
  }
  if (!BASIC_EMAIL_RE.test(trimmed)) {
    return "올바른 이메일 형식을 입력해 주세요.";
  }
  return null;
}

export function validatePassword(raw: string): string | null {
  if (!raw) {
    return "비밀번호를 입력해 주세요.";
  }
  const length = Array.from(raw).length;
  if (length < 8) {
    return "비밀번호는 8자 이상 입력해 주세요.";
  }
  if (length > 128) {
    return "비밀번호는 128자 이하로 입력해 주세요.";
  }
  if (!HAS_LETTER_RE.test(raw) || !HAS_DIGIT_RE.test(raw)) {
    return "영문과 숫자를 각각 1자 이상 넣어 주세요.";
  }
  return null;
}

export function evaluatePasswordStrength(raw: string): PasswordStrength {
  if (!raw) {
    return {
      level: "weak",
      label: "약함",
      percent: 0,
      hint: "8자 이상, 영문과 숫자를 각각 1자 이상 넣어 주세요.",
    };
  }

  const ruleError = validatePassword(raw);
  if (ruleError) {
    return {
      level: "weak",
      label: "약함",
      percent: 33,
      hint: ruleError,
    };
  }

  const classes = [
    HAS_LOWER_RE.test(raw),
    HAS_UPPER_RE.test(raw),
    HAS_DIGIT_RE.test(raw),
    HAS_SYMBOL_RE.test(raw),
  ].filter(Boolean).length;

  const length = Array.from(raw).length;
  let score = 0;
  if (length >= 10) score += 1;
  if (length >= 12) score += 1;
  if (classes >= 3) score += 1;
  if (classes >= 4) score += 1;

  if (score >= 3) {
    return {
      level: "strong",
      label: "강함",
      percent: 100,
      hint: null,
    };
  }
  if (score >= 1) {
    return {
      level: "medium",
      label: "보통",
      percent: 66,
      hint: "대소문자·기호를 섞거나 12자 이상으로 만들면 더 안전해요.",
    };
  }
  return {
    level: "weak",
    label: "약함",
    percent: 33,
    hint: "길이를 늘리거나 대문자·기호를 섞어 보세요.",
  };
}

export function normalizeNickname(raw: string): string {
  return raw.normalize("NFKC").trim();
}

export function validateNickname(raw: string): string | null {
  if (CONTROL_OR_FORMAT_RE.test(raw)) {
    return "닉네임에 사용할 수 없는 문자가 들어 있어요.";
  }
  const normalized = normalizeNickname(raw);
  if (!normalized) {
    return "닉네임을 입력해 주세요.";
  }
  if (normalized.length < 2 || normalized.length > 12) {
    return "닉네임은 2~12자로 입력해 주세요.";
  }
  if (!NICKNAME_ALLOWED_RE.test(normalized)) {
    return "닉네임은 한글·영문·숫자·밑줄(_)만 사용할 수 있어요.";
  }
  return null;
}
