import { describe, expect, it } from "vitest";
import { queriesFor } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import { isSettingsPath, SETTINGS_HUB, SETTINGS_SECTIONS } from "@/lib/settingsHub";

describe("Settings page", () => {
  it("opens the five pages that left the sidebar, Text and voice first", () => {
    const hrefs = SETTINGS_SECTIONS.flatMap((s) => s.pages.map((p) => p.href));
    expect(hrefs).toEqual(["/chat/accessibility", "/chat/settings", "/chat/profile", "/chat/account", "/chat/feedback"]);
  });

  it("does not take the path of Your assistant (/chat/settings)", () => {
    expect(SETTINGS_HUB).not.toBe("/chat/settings");
  });

  it("counts itself and the pages it opens as Settings in the menu", () => {
    expect(isSettingsPath(SETTINGS_HUB)).toBe(true);
    expect(isSettingsPath("/chat/accessibility")).toBe(true);
    expect(isSettingsPath("/chat/account")).toBe(true);
    expect(isSettingsPath("/chat/memories")).toBe(false);
    expect(isSettingsPath("/chat")).toBe(false);
    expect(isSettingsPath("/chat/settings-x")).toBe(false);
  });

  it("prefetches what it needs for the Guest badge", () => {
    expect(queriesFor(SETTINGS_HUB).map((q) => q.queryKey)).toEqual([keys.me, keys.authConfig]);
  });
});
