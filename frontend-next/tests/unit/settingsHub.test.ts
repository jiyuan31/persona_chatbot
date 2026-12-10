import { describe, expect, it } from "vitest";
import { queriesFor } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import { isSettingsPath, SETTINGS_ELSEWHERE, SETTINGS_FEEDBACK, SETTINGS_HUB, SETTINGS_PAGES } from "@/lib/settingsHub";

describe("Settings page", () => {
  it("opens the five pages that left the sidebar, Text and voice first", () => {
    const hrefs = [...SETTINGS_PAGES.map((p) => p.href), SETTINGS_FEEDBACK.href];
    expect(hrefs).toEqual(["/chat/accessibility", "/chat/settings", "/chat/profile", "/chat/account", "/chat/feedback"]);
  });

  it("also leads to the mood and memory settings, without taking them from Check-in and Chat", () => {
    expect(SETTINGS_ELSEWHERE.map((p) => p.href)).toEqual(["/chat/mood#mood-tracking", "/chat/memories"]);
    expect(isSettingsPath("/chat/mood")).toBe(false);
    expect(isSettingsPath("/chat/feedback")).toBe(true);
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
    // The Guest badge, and the text size at the top.
    expect(queriesFor(SETTINGS_HUB).map((q) => q.queryKey)).toEqual([keys.me, keys.authConfig, keys.accessibility]);
  });
});
