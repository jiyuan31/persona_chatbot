import Link from "next/link";
import { MenuIcon, type MenuIconName } from "@/components/MenuIcons";
import { CHECK_IN_HREF } from "@/lib/appNav";
import { MOOD_HREF, WELLBEING_HREF } from "@/lib/wellbeing";

const TABS: { key: string; href: string; label: string; short: string; icon: MenuIconName }[] = [
  // The same words on a phone as on a computer: a short "Check-in" tab under
  // the "Check-in" menu item read as the menu item's name again.
  { key: "check-in", href: CHECK_IN_HREF, label: "Mood check-in", short: "Mood check-in", icon: "wellbeing" },
  { key: "mood", href: MOOD_HREF, label: "Your mood", short: "Your mood", icon: "chart" },
  // Not "Check-ins": beside "Mood check-in" that read as the same thing.
  // A soft hyphen: on a narrow phone at the largest text it breaks as
  // "Question-naires" rather than running into the next tab.
  { key: "check-ins", href: WELLBEING_HREF, label: "Questionnaires", short: "Question­naires", icon: "summaries" },
];

/**
 * Check-in's three pages (the menu item): today's mood check-in, the mood
 * over time, and the questionnaires. Underlined tabs in the page's top band,
 * as in Chat (ChatTopBar), with the same short labels under icons when the
 * page is narrow. They were pills under a "Check-in" title bar, which said
 * the menu item's name again.
 */
export function WellbeingTabs({ current }: { current: "check-in" | "mood" | "check-ins" }) {
  return (
    <nav className="chat-tabs section-tabs" aria-label="Check-in">
      {TABS.map((tab) => (
        <Link
          key={tab.key}
          href={tab.href}
          className="chat-tab"
          aria-current={current === tab.key ? "page" : undefined}
          aria-label={tab.label}
        >
          <MenuIcon name={tab.icon} />
          <span className="topbar-long">{tab.label}</span>
          <span className="topbar-short" aria-hidden="true">
            {tab.short}
          </span>
        </Link>
      ))}
    </nav>
  );
}
