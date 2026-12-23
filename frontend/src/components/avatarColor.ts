import { buildingColorVar, type BuildingSlug } from "@/styles/tokens";

const AVATAR_BUILDINGS: readonly BuildingSlug[] = [
  "os",
  "network",
  "db",
  "ds",
  "control-room",
  "hall",
  "lounge",
  "conference",
];

/** 같은 닉네임은 어느 화면에서나 같은 색이 되게 글자 값으로 고른다. */
export function avatarColor(nickname: string): string {
  let sum = 0;
  for (const char of nickname) sum = (sum * 31 + (char.codePointAt(0) ?? 0)) % 9973;
  return buildingColorVar(AVATAR_BUILDINGS[sum % AVATAR_BUILDINGS.length]!);
}
