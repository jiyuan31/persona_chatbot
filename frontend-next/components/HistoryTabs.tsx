import Link from "next/link";
import { PageIntro } from "./PageIntro";

export const HISTORY_HREF = "/chat/history";
export const MEMORIES_HREF = "/chat/memories";
export const SUMMARIES_HREF = "/chat/summaries";

/**
 * History's two tabs: the conversations, and the summaries the user kept of
 * them. Both are the user's own record of what was said; the summaries used
 * to share a page with Memories, but memories are for the assistant (what it
 * uses when you talk) and summaries for the user (the assistant does not read
 * them unless a chat is started from one), so one name for both blurred that.
 */
const TABS = {
  conversations: {
    href: HISTORY_HREF,
    label: "Conversations",
    intro: "Your saved conversations, newest first. Open one to carry on.",
  },
  summaries: {
    href: SUMMARIES_HREF,
    label: "Summaries",
    intro: "Summaries you chose to keep, for you to read. I don’t use them unless you start a chat from one.",
  },
} as const;

export function HistoryTabs({ current }: { current: keyof typeof TABS }) {
  const intro = TABS[current].intro;
  return (
    <>
      {/* The same tabs as Check-in's pills inside a page (styles/layout.css .wellbeing-tabs). */}
      <nav className="wellbeing-tabs history-tabs" aria-label="History">
        {(Object.keys(TABS) as (keyof typeof TABS)[]).map((key) => (
          <Link
            key={key}
            href={TABS[key].href}
            className="wellbeing-tab"
            aria-current={current === key ? "page" : undefined}
          >
            {TABS[key].label}
          </Link>
        ))}
      </nav>
      {intro && <PageIntro className="history-intro" text={intro} />}
    </>
  );
}
