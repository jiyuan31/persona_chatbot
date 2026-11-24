import { describe, expect, it } from "vitest";
import { defaultPrivacyMode, privacySwitch } from "@/lib/privacy";

describe("defaultPrivacyMode", () => {
  it("starts conversations saved", () => {
    expect(defaultPrivacyMode("talk")).toBe("saved");
    expect(defaultPrivacyMode("information")).toBe("saved");
    expect(defaultPrivacyMode("plan")).toBe("saved");
  });

  it("starts reflecting on the day private", () => {
    expect(defaultPrivacyMode("journal")).toBe("ephemeral");
  });
});

describe("privacySwitch", () => {
  it("offers the other mode", () => {
    expect(privacySwitch("saved")).toEqual({ to: "ephemeral", label: "Make private" });
    expect(privacySwitch("ephemeral")).toEqual({ to: "saved", label: "Save it instead" });
  });
});
