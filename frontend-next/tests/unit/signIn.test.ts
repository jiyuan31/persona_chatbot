import { describe, expect, it } from "vitest";
import { safeReturnPath } from "@/lib/signIn";

describe("safeReturnPath", () => {
  it("keeps a path on this site", () => {
    expect(safeReturnPath("/setup")).toBe("/setup");
    expect(safeReturnPath("/chat/account")).toBe("/chat/account");
  });

  it("falls back to Account for anything else", () => {
    expect(safeReturnPath("//evil.example/setup")).toBe("/chat/account");
    expect(safeReturnPath("https://evil.example")).toBe("/chat/account");
    expect(safeReturnPath(undefined)).toBe("/chat/account");
  });
});
