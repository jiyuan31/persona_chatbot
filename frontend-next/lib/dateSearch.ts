/**
 * "Find a conversation" also understands dates, so a conversation can be
 * found by when it happened as well as by a word in it:
 *
 *   today · yesterday · this week · last week · this month · last month
 *   a weekday: "Monday" (the latest one, today included)
 *   a month: "November", "Nov 2025", "November 2025"
 *   a day: "3 November", "November 3", "3rd Nov", "3 November 2025"
 *
 * The whole text must be a date; anything else is searched as words, as
 * before. A day or month without a year is the latest one that is not in the
 * future. Weeks start on Monday. Matched against the day a conversation was
 * last talked in, the date its row shows (backend/conversation/repository.py).
 */

export type DateRange = { since: Date; until: Date };

const MONTHS = [
  "january",
  "february",
  "march",
  "april",
  "may",
  "june",
  "july",
  "august",
  "september",
  "october",
  "november",
  "december",
];
// In Date.getDay() order.
const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

const day = (y: number, m: number, d: number) => new Date(y, m, d);
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

/** A month by name; short forms ("Nov", "Sept") only beside a day or year. */
function monthIndex(word: string, allowShort: boolean): number {
  const full = MONTHS.indexOf(word);
  if (full >= 0) return full;
  if (!allowShort) return -1;
  if (word === "sept") return 8;
  return word.length === 3 ? MONTHS.findIndex((m) => m.startsWith(word)) : -1;
}

const asDay = (word: string) => (/^\d{1,2}$/.test(word) && +word >= 1 && +word <= 31 ? +word : null);
const asYear = (word: string) => (/^\d{4}$/.test(word) ? +word : null);

/** The dates the text stands for, or null when it is not a date. */
export function parseDateSearch(text: string, now: Date = new Date()): DateRange | null {
  const t = text
    .toLowerCase()
    .replace(/,/g, " ")
    .replace(/\b(\d{1,2})(st|nd|rd|th)\b/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (!t) return null;

  const y = now.getFullYear();
  const m = now.getMonth();
  const today = day(y, m, now.getDate());
  if (t === "today") return { since: today, until: addDays(today, 1) };
  if (t === "yesterday") return { since: addDays(today, -1), until: today };

  const monday = addDays(today, -((today.getDay() + 6) % 7));
  if (t === "this week") return { since: monday, until: addDays(monday, 7) };
  if (t === "last week") return { since: addDays(monday, -7), until: monday };
  if (t === "this month") return { since: day(y, m, 1), until: day(y, m + 1, 1) };
  if (t === "last month") return { since: day(y, m - 1, 1), until: day(y, m, 1) };

  const weekday = WEEKDAYS.indexOf(t);
  if (weekday >= 0) {
    const date = addDays(today, -((today.getDay() - weekday + 7) % 7));
    return { since: date, until: addDays(date, 1) };
  }

  const words = t.split(" ");

  // A month, with or without its year.
  if (words.length <= 2) {
    const month = monthIndex(words[0], words.length === 2);
    const year = words.length === 2 ? asYear(words[1]) : null;
    if (month >= 0 && (words.length === 1 || year !== null)) {
      const inYear = year ?? (month > m ? y - 1 : y);
      return { since: day(inYear, month, 1), until: day(inYear, month + 1, 1) };
    }
  }

  // A day: "3 November" or "November 3", with or without its year.
  if (words.length === 2 || words.length === 3) {
    let date: number | null = null;
    let month = -1;
    if (asDay(words[0]) !== null) {
      date = asDay(words[0]);
      month = monthIndex(words[1], true);
    } else if (asDay(words[1]) !== null) {
      date = asDay(words[1]);
      month = monthIndex(words[0], true);
    }
    const year = words.length === 3 ? asYear(words[2]) : null;
    if (date !== null && month >= 0 && (words.length === 2 || year !== null)) {
      let found = day(year ?? y, month, date);
      if (year === null && found > today) found = day(y - 1, month, date);
      // No 31 February: the date rolled over into the next month.
      if (found.getMonth() !== month) return null;
      return { since: found, until: addDays(found, 1) };
    }
  }

  return null;
}
