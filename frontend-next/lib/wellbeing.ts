import { APP_LOCALE } from "./dates";
import { localDay } from "./moodGreeting";
import type { Questionnaire } from "./types";

/** The Wellbeing tile opens the check-ins; Your mood is its second tab. */
export const WELLBEING_HREF = "/chat/wellbeing";
export const MOOD_HREF = "/chat/mood";

/** The tile's aria-current: "page" on the check-ins, "true" on Your mood (its other tab). */
export function wellbeingCurrent(pathname: string): "page" | "true" | undefined {
  if (pathname === WELLBEING_HREF) return "page";
  if (pathname === MOOD_HREF) return "true";
  return undefined;
}

/**
 * Each check-in's picture and colour on the page. The colours are the
 * Support page's section colours (styles/layout.css), so they follow the
 * theme and high-contrast settings.
 */
export const LOOK: Record<string, { emoji: string; accent: string }> = {
  phq4: { emoji: "🌤️", accent: "talk" },
  gad7: { emoji: "🌀", accent: "learn" },
  tils: { emoji: "🤝", accent: "community" },
  rcwbs: { emoji: "🌱", accent: "break" },
};
export const lookOf = (id: string) => LOOK[id] ?? { emoji: "💬", accent: "talk" };

const DAY = new Intl.DateTimeFormat(APP_LOCALE, { month: "long", day: "numeric" });
const SHORT_DAY = new Intl.DateTimeFormat(APP_LOCALE, { month: "short", day: "numeric" });

/** "every 2 weeks", "about once a month", "every 3 months". */
export function intervalWords(days: number | null): string | null {
  if (days === null) return null;
  if (days % 7 === 0 && days < 28) return days === 7 ? "every week" : `every ${days / 7} weeks`;
  if (days >= 28 && days <= 31) return "about once a month";
  if (days % 30 === 0) return `every ${days / 30} months`;
  return `every ${days} days`;
}

export function questionCount(q: Questionnaire): number {
  return q.sections.reduce((n, s) => n + s.items.length, 0);
}

/** "4 questions · about 1 minute". */
export function questionnaireMeta(q: Questionnaire): string {
  const count = questionCount(q);
  return `${count} question${count === 1 ? "" : "s"} · about ${q.minutes} minute${q.minutes === 1 ? "" : "s"}`;
}

/** The status pill: suggested now, not started, or when it is next suggested. */
export function dueLine(q: Questionnaire): string {
  if (q.due) return q.last ? "Suggested again now" : "Not answered yet";
  if (q.next_due) return `Next suggested ${DAY.format(new Date(q.next_due))}`;
  return "";
}

/** How many questionnaires are suggested now, for the Wellbeing tile. */
export function dueCount(questionnaires: Questionnaire[]): number {
  return questionnaires.filter((q) => q.due).length;
}

/** Follow-ups (GAD-7) appear only once suggested or answered. */
export function shownQuestionnaires(questionnaires: Questionnaire[]): Questionnaire[] {
  return questionnaires.filter((q) => !q.follow_up_only || q.due || q.last);
}

export function answeredDay(iso: string): string {
  return DAY.format(new Date(iso));
}

export function shortDay(iso: string): string {
  return SHORT_DAY.format(new Date(iso));
}

/** Where a total sits on the meter, from 0 to 100. */
export function meterPosition(q: Questionnaire, total: number): number {
  const span = q.score_max - q.score_min;
  if (span <= 0) return 0;
  return Math.min(100, Math.max(0, ((total - q.score_min) / span) * 100));
}

/** The bands with a score range, each with its share of the meter. */
export function meterBands(q: Questionnaire) {
  const span = q.score_max - q.score_min + 1;
  return q.bands
    .filter((b) => b.low !== null && b.high !== null)
    .map((b) => ({ ...b, width: (((b.high as number) - (b.low as number) + 1) / span) * 100 }));
}

// "Not now" on the start screen's check-in card pauses the card until the
// check-in it showed would next be suggested, not just for the day: with
// several check-ins due, a daily card was one more thing to turn down
// (CareMirror, Shi et al. 2026, §6.1.2, §7.3.1). The Wellbeing tile still
// counts what is due, so the user can start one at any time.
// The stored value is the last local day the card stays hidden (YYYY-MM-DD);
// an older value, written by the day-only version, is that same day.
const SNOOZE_KEY = "wellbeing-check-in-snoozed";
/** A follow-up has no interval of its own: pause the card this long. */
const FOLLOW_UP_SNOOZE_DAYS = 14;

type SnoozeStore = Pick<Storage, "getItem" | "setItem">;

function snoozeStore(): SnoozeStore | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** How many days "Not now" pauses the card: until this check-in would next be suggested. */
export function snoozeDays(q: Pick<Questionnaire, "every_days">): number {
  return Math.max(1, q.every_days ?? FOLLOW_UP_SNOOZE_DAYS);
}

/** The last local day hidden by "Not now" on `now` for `days` days, today included. */
export function snoozeUntil(days: number, now = new Date()): string {
  return localDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() + Math.max(1, days) - 1));
}

export function checkInSnoozed(now = new Date(), storage: SnoozeStore | null = snoozeStore()): boolean {
  try {
    const until = storage?.getItem(SNOOZE_KEY);
    return Boolean(until) && localDay(now) <= (until as string);
  } catch {
    return false;
  }
}

export function snoozeCheckIn(
  q: Pick<Questionnaire, "every_days">,
  now = new Date(),
  storage: SnoozeStore | null = snoozeStore(),
): void {
  try {
    storage?.setItem(SNOOZE_KEY, snoozeUntil(snoozeDays(q), now));
  } catch {
    // Private mode or blocked storage: the card simply shows again next time.
  }
}

/** The check-in to offer on the start screen: a suggested follow-up first, then the first one due. */
export function checkInToOffer(questionnaires: Questionnaire[]): Questionnaire | null {
  return (
    questionnaires.find((q) => q.due && q.follow_up_only) ?? questionnaires.find((q) => q.due && !q.follow_up_only) ?? null
  );
}
