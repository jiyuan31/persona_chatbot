import type { MenuIconName } from "@/components/MenuIcons";
import { isSettingsPath, SETTINGS_HUB } from "@/lib/settingsHub";

/**
 * The app's main menu (components/AppNav.tsx), always on screen: a column
 * on the left, or a bar along the bottom of a phone. Every feature is one
 * tap away from wherever the person is, in one plain list, so after the
 * mood check-in they can go straight on to the chat (a hidden menu left
 * people with nowhere to go next).
 *
 * `short` is the label on a phone's bottom bar, where seven items share
 * the width.
 */
export type NavItem = {
  href: string;
  label: string;
  short: string;
  icon: MenuIconName;
  /** Other paths that belong to this item, so it stays highlighted on them. */
  matches: (pathname: string) => boolean;
};

/** /chat, /chat/new and /chat/<conversation id>. */
export function isConversationPath(pathname: string): boolean {
  return pathname === "/chat" || pathname === "/chat/new" || /^\/chat\/[0-9a-f-]{36}$/i.test(pathname);
}

/** The Chat section: the conversations, and the memories and summaries kept from them. */
export function isChatSectionPath(pathname: string): boolean {
  return (
    isConversationPath(pathname) ||
    pathname === "/chat/history" ||
    pathname === "/chat/memories" ||
    pathname === "/chat/summaries"
  );
}

/** The Photo album (app/chat/photos). */
export const PHOTOS_HREF = "/chat/photos";

/** The first page after logging in (app/chat/check-in). */
export const CHECK_IN_HREF = "/chat/check-in";

export const NAV_ITEMS: NavItem[] = [
  {
    href: CHECK_IN_HREF,
    // "Check-in", not "Mood check-in": it holds the questionnaires too.
    label: "Check-in",
    short: "Check-in",
    icon: "wellbeing",
    // Your mood and the questionnaires are its other tabs (components/WellbeingTabs).
    matches: (p) => p === CHECK_IN_HREF || p === "/chat/mood" || p === "/chat/wellbeing",
  },
  {
    href: "/chat",
    label: "Chat",
    short: "Chat",
    icon: "assistant",
    matches: isChatSectionPath,
  },
  {
    href: PHOTOS_HREF,
    label: "Photo album",
    short: "Photo album",
    icon: "photo",
    matches: (p) => p === PHOTOS_HREF,
  },
  {
    href: "/chat/reminders",
    label: "Reminders",
    short: "Reminders",
    icon: "reminders",
    matches: (p) => p === "/chat/reminders",
  },
  {
    href: "/chat/games",
    // "Games", as the page is called (and it has a dozen); "Game" read as one.
    label: "Games",
    short: "Games",
    icon: "games",
    // The sticker album is part of Games.
    matches: (p) => p === "/chat/games" || p.startsWith("/chat/games/"),
  },
  {
    href: "/chat/groups",
    label: "Support",
    short: "Support",
    icon: "groups",
    matches: (p) => p === "/chat/groups",
  },
  {
    href: SETTINGS_HUB,
    label: "Settings",
    short: "Settings",
    icon: "gear",
    matches: isSettingsPath,
  },
];

/** "page" on the item's own page, "true" on a page that belongs to it. */
export function navCurrent(item: NavItem, pathname: string): "page" | "true" | undefined {
  if (pathname === item.href) return "page";
  return item.matches(pathname) ? "true" : undefined;
}
