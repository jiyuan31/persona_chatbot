import type { MenuIconName } from "@/components/MenuIcons";

/**
 * The Settings page: one sidebar tile for the pages people set up once and
 * rarely visit, so the sidebar keeps its room for the conversation list.
 * Its own path, because /chat/settings is Your assistant and existing
 * links to every page below keep working.
 */
export const SETTINGS_HUB = "/chat/all-settings";

export type SettingsPage = {
  href: string;
  title: string;
  description: string;
  icon: MenuIconName;
};

/** In the order shown. Text and voice first: it is the page someone who
    finds the text hard to read needs, and one more tap is enough. Each line
    under a title is short, so every row is two lines and the whole list
    fits on one screen. */
export const SETTINGS_PAGES: SettingsPage[] = [
  {
    href: "/chat/accessibility",
    title: "Text and voice",
    description: "Text size, contrast, voice",
    icon: "text",
  },
  {
    href: "/chat/settings",
    title: "Your assistant",
    description: "Name, style, reply length",
    icon: "assistant",
  },
  {
    href: "/chat/profile",
    title: "About you",
    description: "Name, language, country",
    icon: "profile",
  },
  {
    href: "/chat/account",
    title: "Account",
    description: "Sign in, sign out or switch",
    icon: "account",
  },
];

/**
 * Settings that live beside what they control, listed here too so Settings
 * is where people find them. Not Settings pages themselves: the menu keeps
 * Your mood under Check-in and Memories under Chat.
 */
export const SETTINGS_ELSEWHERE: SettingsPage[] = [
  {
    href: "/chat/mood#mood-tracking",
    title: "Mood tracking",
    description: "On or off, how often I ask",
    icon: "wellbeing",
  },
  {
    href: "/chat/memories",
    title: "Memories",
    description: "What I remember about you",
    icon: "memories",
  },
];

/** Last, as a small link: not a setting, but people look for it here. */
export const SETTINGS_FEEDBACK: SettingsPage = {
  href: "/chat/feedback",
  title: "Send feedback",
  description: "A problem or an idea",
  icon: "feedback",
};

/** The Settings page and every page it opens. */
export function isSettingsPath(pathname: string): boolean {
  return (
    pathname === SETTINGS_HUB ||
    pathname === SETTINGS_FEEDBACK.href ||
    SETTINGS_PAGES.some((page) => page.href === pathname)
  );
}
