import { describe, expect, it } from "vitest";
import { isChatSectionPath, isConversationPath, CHECK_IN_HREF, NAV_ITEMS, navCurrent } from "@/lib/appNav";
import { SETTINGS_HUB } from "@/lib/settingsHub";

const ID = "3f2b8c1e-9d4a-4b6e-8f7a-1c2d3e4f5a6b";

function current(pathname: string): string[] {
  return NAV_ITEMS.filter((item) => navCurrent(item, pathname)).map((item) => item.label);
}

describe("Main menu", () => {
  it("lists the features in order, Check-in first", () => {
    expect(NAV_ITEMS.map((i) => i.label)).toEqual([
      "Check-in",
      "Chat",
      "Photo album",
      "Reminders",
      "Games",
      "Support",
      "Settings",
    ]);
    expect(NAV_ITEMS[0].href).toBe(CHECK_IN_HREF);
  });

  it("calls the chat Chat, so it is not mistaken for Support", () => {
    const labels = NAV_ITEMS.map((i) => i.label);
    expect(labels.filter((l) => l.startsWith("Support"))).toEqual(["Support"]);
  });

  it("highlights exactly one item on every page", () => {
    for (const path of [
      CHECK_IN_HREF,
      "/chat/wellbeing",
      "/chat",
      "/chat/new",
      `/chat/${ID}`,
      "/chat/memories",
      "/chat/summaries",
      "/chat/photos",
      "/chat/reminders",
      "/chat/games",
      "/chat/games/album",
      "/chat/groups",
      SETTINGS_HUB,
      "/chat/accessibility",
      "/chat/feedback",
    ]) {
      expect(current(path), path).toHaveLength(1);
    }
  });

  it("keeps Chat highlighted on the memories and summaries kept from it", () => {
    expect(current("/chat/memories")).toEqual(["Chat"]);
    expect(current("/chat/summaries")).toEqual(["Chat"]);
    expect(current(`/chat/${ID}`)).toEqual(["Chat"]);
  });

  it("keeps Check-in highlighted on Your mood and the questionnaires", () => {
    expect(current("/chat/wellbeing")).toEqual(["Check-in"]);
    expect(current("/chat/mood")).toEqual(["Check-in"]);
  });

  it("marks the item's own page as the page, and its sub-pages as part of it", () => {
    const chat = NAV_ITEMS.find((i) => i.label === "Chat")!;
    expect(navCurrent(chat, "/chat")).toBe("page");
    expect(navCurrent(chat, "/chat/memories")).toBe("true");
    const game = NAV_ITEMS.find((i) => i.label === "Games")!;
    expect(navCurrent(game, "/chat/games/album")).toBe("true");
  });

  it("knows which paths are conversations", () => {
    expect(isConversationPath("/chat")).toBe(true);
    expect(isConversationPath("/chat/new")).toBe(true);
    expect(isConversationPath(`/chat/${ID}`)).toBe(true);
    expect(isConversationPath("/chat/memories")).toBe(false);
    expect(isChatSectionPath("/chat/memories")).toBe(true);
    expect(isChatSectionPath("/chat/history")).toBe(true);
    expect(isConversationPath("/chat/history")).toBe(false);
    expect(isChatSectionPath("/chat/groups")).toBe(false);
  });
});
