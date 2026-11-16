/**
 * The interface is in English, so dates are too, whatever language the
 * browser is set to (a Chinese-language browser showed "10月27日" next to
 * English labels). Day-first, 12-hour clock: "27 October", "10:30 am".
 */
export const APP_LOCALE = "en-GB";

const time = new Intl.DateTimeFormat(APP_LOCALE, { hour: "numeric", minute: "2-digit", hour12: true });
const dayMonth = new Intl.DateTimeFormat(APP_LOCALE, { day: "numeric", month: "long" });
const dayMonthYear = new Intl.DateTimeFormat(APP_LOCALE, {
  day: "numeric",
  month: "long",
  year: "numeric",
});
const monthYear = new Intl.DateTimeFormat(APP_LOCALE, { month: "long", year: "numeric" });

function startOfDay(d: Date) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/**
 * The backend stores UTC, but SQLite drops the offset ("2026-10-19T00:52:44").
 * JS would read that as local time, so treat a missing offset as UTC.
 */
export function parseUtc(iso: string): Date {
  return new Date(/(?:[zZ]|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
}

/** "Today, 10:30 am" · "Yesterday" · "3 October" · "3 October 2025". */
export function formatWhen(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "";
  const d = parseUtc(iso);
  if (Number.isNaN(d.getTime())) return "";
  const days = Math.round((startOfDay(now) - startOfDay(d)) / 86_400_000);
  if (days === 0) return `Today, ${time.format(d)}`;
  if (days === 1) return "Yesterday";
  return d.getFullYear() === now.getFullYear() ? dayMonth.format(d) : dayMonthYear.format(d);
}

/** "27 October" · "27 October 2025" (other years). */
export function formatDay(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "";
  const d = parseUtc(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.getFullYear() === now.getFullYear() ? dayMonth.format(d) : dayMonthYear.format(d);
}

/**
 * Which heading a conversation goes under, by calendar day in local time:
 * "Today", "Yesterday", "Last 7 days", "Last 30 days", then one per month
 * ("October 2026"), so an older conversation can be found by when it was.
 * (Everything past 30 days used to share one "Older" heading.)
 */
export function dateGroup(iso: string | null | undefined, now = new Date()): string {
  const d = iso ? parseUtc(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Older";
  const days = Math.round((startOfDay(now) - startOfDay(d)) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "Last 7 days";
  if (days < 30) return "Last 30 days";
  return monthYear.format(d);
}

/**
 * Items under their headings, in the order the headings first appear: the
 * list comes newest first, so the headings do too. Empty headings are left out.
 */
export function groupByDate<T>(
  items: T[],
  when: (item: T) => string | null | undefined,
  now = new Date(),
): { label: string; items: T[] }[] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const label = dateGroup(when(item), now);
    groups.set(label, [...(groups.get(label) ?? []), item]);
  }
  return [...groups].map(([label, grouped]) => ({ label, items: grouped }));
}
