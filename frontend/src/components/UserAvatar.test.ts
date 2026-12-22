import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { avatarColor } from "./avatarColor";
import UserAvatar from "./UserAvatar.vue";

describe("UserAvatar", () => {
  it("닉네임 첫 글자를 보이고 낭독기에서는 숨긴다", () => {
    const wrapper = mount(UserAvatar, { props: { nickname: "bit연구원" } });
    expect(wrapper.text()).toBe("B");
    expect(wrapper.attributes("aria-hidden")).toBe("true");
  });

  it("탈퇴한 연구원은 회색 자리로 둔다", () => {
    const wrapper = mount(UserAvatar, { props: { nickname: null } });
    expect(wrapper.text()).toBe("");
    expect(wrapper.attributes("style")).toContain("--color-ink-subtle");
  });

  it("같은 닉네임은 늘 같은 색이고 여러 색이 쓰인다", () => {
    expect(avatarColor("스케줄러")).toBe(avatarColor("스케줄러"));
    const names = ["스케줄러", "패킷여행자", "해시요리사", "트리워커", "비트연구원", "커널탐험가"];
    expect(new Set(names.map(avatarColor)).size).toBeGreaterThan(2);
  });
});
