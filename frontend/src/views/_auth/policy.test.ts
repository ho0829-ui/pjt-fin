import { describe, expect, it } from "vitest";

import {
  evaluatePasswordStrength,
  normalizeNickname,
  validateEmail,
  validateNickname,
  validatePassword,
} from "./policy";

describe("auth policy", () => {
  describe("validateEmail", () => {
    it("accepts valid ASCII email and rejects non-ASCII or malformed addresses", () => {
      expect(validateEmail("user+tag@example.com")).toBeNull();
      expect(validateEmail("  user@sub.example.co.kr  ")).toBeNull();
      expect(validateEmail("")).not.toBeNull();
      expect(validateEmail("한글@example.com")).not.toBeNull();
      expect(validateEmail("user@예시.kr")).not.toBeNull();
      expect(validateEmail("not-an-email")).not.toBeNull();
      expect(validateEmail("user@domain")).not.toBeNull();
    });
  });

  describe("validatePassword & evaluatePasswordStrength", () => {
    it("enforces 8..128 code-point length boundaries (including astral characters) and letter + digit requirement", () => {
      expect(validatePassword("a1b2c3d")).not.toBeNull(); // 7 chars
      expect(validatePassword("a1b2c3d4")).toBeNull(); // 8 chars
      expect(validatePassword(`a1${"x".repeat(126)}`)).toBeNull(); // 128 chars
      expect(validatePassword(`a1${"x".repeat(127)}`)).not.toBeNull(); // 129 chars
      expect(validatePassword("12345678")).not.toBeNull(); // digits only
      expect(validatePassword("abcdefgh")).not.toBeNull(); // letters only

      // Astral Unicode characters (2 UTF-16 code units each) count as 1 code point each
      const astral = "\u{1F680}";
      expect(validatePassword(`a1${astral.repeat(3)}`)).not.toBeNull(); // 5 code points (UTF-16 len 8)
      expect(validatePassword(`a1${astral.repeat(6)}`)).toBeNull(); // 8 code points
      expect(validatePassword(`a1${astral.repeat(126)}`)).toBeNull(); // 128 code points
      expect(validatePassword(`a1${astral.repeat(127)}`)).not.toBeNull(); // 129 code points
    });

    it("evaluates weak, medium, and strong strength levels with rule hints", () => {
      const invalid = evaluatePasswordStrength("12345678");
      expect(invalid.level).toBe("weak");
      expect(invalid.hint).toContain("영문과 숫자");

      const weakValid = evaluatePasswordStrength("abcd1234");
      expect(weakValid.level).toBe("weak");

      const medium = evaluatePasswordStrength("Abcd123456");
      expect(medium.level).toBe("medium");

      const strong = evaluatePasswordStrength("Abcd1234!@#$");
      expect(strong.level).toBe("strong");
      expect(strong.hint).toBeNull();
    });
  });

  describe("validateNickname", () => {
    it("enforces 2..12 length, NFKC normalization, allowed chars, and rejects control/format chars", () => {
      expect(validateNickname("가")).not.toBeNull(); // 1 char
      expect(validateNickname("가나")).toBeNull(); // 2 chars
      expect(validateNickname("가나다라마바사아자차카타")).toBeNull(); // 12 chars
      expect(validateNickname("가나다라마바사아자차카타파")).not.toBeNull(); // 13 chars

      // Full-width (전각) characters normalize via NFKC to valid ASCII
      expect(normalizeNickname("  ＡＢ１２_  ")).toBe("AB12_");
      expect(validateNickname("  ＡＢ１２_  ")).toBeNull();

      // Control (Cc) and format (Cf) characters are rejected
      expect(validateNickname("ab\ncd")).not.toBeNull();
      expect(validateNickname("ab\u200Bcd")).not.toBeNull();
      expect(validateNickname("ab\u202Ecd")).not.toBeNull();

      // Disallowed punctuation/space
      expect(validateNickname("bad name")).not.toBeNull();
      expect(validateNickname("bad-name")).not.toBeNull();
    });
  });
});
