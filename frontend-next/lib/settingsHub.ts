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
    finds the text hard to read needs, and one more tap is enough. */
export const SETTINGS_SECTIONS: { heading: string; pages: SettingsPage[] }[] = [
  {
    heading: "Your settings",
    pages: [
      {
        href: "/chat/accessibility",
        title: "Text and voice",
        description: "Text size, contrast, voice messages and reading replies aloud.",
        icon: "text",
      },
      {
        href: "/chat/settings",
        title: "Your assistant",
        description: "How your assistant talks: its name, style and how long its replies are.",
        icon: "settings",
      },
      {
        href: "/chat/profile",
        title: "About you",
        description: "Your name, language, country and what you would like help with.",
        icon: "profile",
      },
      {
        href: "/chat/account",
        title: "Account",
        description: "Sign in to keep your conversations on all your devices, or sign out.",
        icon: "account",
      },
    ],
  },
  {
    heading: "Help",
    pages: [
      {
        href: "/chat/feedback",
        title: "Send feedback",
        description: "Tell us about a problem or suggest an idea.",
        icon: "feedback",
      },
    ],
  },
];

/** The Settings page and every page it opens. */
export function isSettingsPath(pathname: string): boolean {
  return (
    pathname === SETTINGS_HUB ||
    SETTINGS_SECTIONS.some((section) => section.pages.some((page) => page.href === pathname))
  );
}
