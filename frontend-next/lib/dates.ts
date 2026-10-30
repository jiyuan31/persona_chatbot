const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const dayMonth = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long" });
const dayMonthYear = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "long",
  year: "numeric",
});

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

/** "Today, 10:30 AM" · "Yesterday" · "3 October" · "3 October 2025". */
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

/** Headings for the conversation list, newest first. */
export const DATE_GROUPS = ["Today", "Yesterday", "Last 7 days", "Last 30 days", "Older"] as const;
export type DateGroup = (typeof DATE_GROUPS)[number];

/** Which heading a conversation goes under, by calendar day in local time. */
export function dateGroup(iso: string | null | undefined, now = new Date()): DateGroup {
  const d = iso ? parseUtc(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Older";
  const days = Math.round((startOfDay(now) - startOfDay(d)) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "Last 7 days";
  if (days < 30) return "Last 30 days";
  return "Older";
}

/** Items under their headings, keeping their order; empty headings are left out. */
export function groupByDate<T>(
  items: T[],
  when: (item: T) => string | null | undefined,
  now = new Date(),
): { label: DateGroup; items: T[] }[] {
  const groups = new Map<DateGroup, T[]>();
  for (const item of items) {
    const label = dateGroup(when(item), now);
    groups.set(label, [...(groups.get(label) ?? []), item]);
  }
  return DATE_GROUPS.filter((label) => groups.has(label)).map((label) => ({ label, items: groups.get(label)! }));
}
