import { FEELINGS } from "./checkIn";
import { localDay } from "./moodGreeting";
import type { CheckInMood, MoodEntry } from "./types";

/**
 * How moods are shown on the mood page (app/chat/mood/page.tsx).
 *
 * Three groups share the check-in chips' colours and emoji: "okay" (green),
 * "tired" (amber) and "low" (rose). The colours also get darker from okay
 * to low, so they differ in lightness as well as hue, and a word is always
 * shown with them (CareMirror, Shi et al. 2026, §6.2.2).
 */
export type MoodGroup = "okay" | "tired" | "low";

/**
 * The one set of words for a mood, everywhere on the page: the same words
 * as the check-in buttons, so a mood reads the same whether the user chose
 * it or it was guessed.
 */
export const GROUP_WORD: Record<MoodGroup, string> = { okay: "Doing okay", tired: "Tired", low: "Struggling" };

const CHOSEN_GROUP: Record<CheckInMood, MoodGroup> = { okay: "okay", tired: "tired", struggling: "low" };

/**
 * The Mood check-in's feelings marked as each group ("Happy, Okay"), for the
 * key on Your mood. The check-in has six feelings and this page three
 * groups, so a check-in of "Worried" is marked as Struggling: without the key
 * saying so, the feeling the user chose seemed to be missing. Empty when the
 * group is the one feeling of the same name (Tired).
 */
export function feelingsIn(group: MoodGroup): string {
  const words = FEELINGS.filter((f) => CHOSEN_GROUP[f.mood] === group).map((f) => f.label);
  return words.length === 1 && words[0] === GROUP_WORD[group] ? "" : words.join(", ");
}

// The assistant's guesses (backend Affect values): the group, and how the turn sounded.
const GUESSED: Record<string, { group: MoodGroup; sounded: string }> = {
  positive: { group: "okay", sounded: "positive" },
  neutral: { group: "okay", sounded: "calm" },
  uncertain: { group: "okay", sounded: "unsure" },
  tired: { group: "tired", sounded: "tired" },
  worried: { group: "low", sounded: "worried" },
  sad: { group: "low", sounded: "sad" },
  frustrated: { group: "low", sounded: "frustrated" },
  angry: { group: "low", sounded: "angry" },
};

export const GROUP_EMOJI: Record<MoodGroup, string> = { okay: "🙂", tired: "😴", low: "😞" };

/** The CSS modifier for a group: the same tints as the mood chips. */
export const groupClass = (group: MoodGroup) => (group === "low" ? "struggling" : group);

/** ``sounded``: for a guess, how the message sounded ("worried"), said beside "my guess". */
export type ShownMood = { group: MoodGroup; word: string; guess: boolean; sounded?: string };

/** The mood to show for an entry: the user's own choice wins over the guess. */
export function shownMood(entry: MoodEntry): ShownMood | null {
  if (entry.chosen) {
    const group = CHOSEN_GROUP[entry.chosen];
    return { group, word: GROUP_WORD[group], guess: false };
  }
  const guessed = entry.guessed ? GUESSED[entry.guessed] : undefined;
  return guessed ? { group: guessed.group, word: GROUP_WORD[guessed.group], guess: true, sounded: guessed.sounded } : null;
}

/** A day's (or a calendar mark's) words: "mostly doing okay", in the same vocabulary as everywhere else. */
export const DAY_WORD: Record<MoodGroup, string> = {
  okay: "mostly doing okay",
  tired: "mostly tired",
  low: "mostly struggling",
};

/** The mood that stands for several entries: the most common group, a chosen mood counting twice, a tie to the latest. */
export function mainMood(entries: MoodEntry[]): ShownMood | null {
  const newestFirst = entries.slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const weights = new Map<MoodGroup, number>();
  for (const entry of newestFirst) {
    const shown = shownMood(entry);
    if (shown) weights.set(shown.group, (weights.get(shown.group) ?? 0) + (shown.guess ? 1 : 2));
  }
  let best: MoodGroup | null = null;
  let bestWeight = 0;
  for (const entry of newestFirst) {
    const shown = shownMood(entry);
    if (shown && (weights.get(shown.group) ?? 0) > bestWeight) {
      best = shown.group;
      bestWeight = weights.get(shown.group) ?? 0;
    }
  }
  if (!best) return null;
  // "You chose" when the user picked this mood at least once in the group.
  const chosen = newestFirst.some((e) => e.chosen && CHOSEN_GROUP[e.chosen] === best);
  return { group: best, word: GROUP_WORD[best], guess: !chosen };
}

export type ConversationMood = {
  /** day + conversation: one row on the page. */
  key: string;
  day: string;
  conversationId: string;
  title: string | null;
  /** Newest first. */
  entries: MoodEntry[];
  mood: ShownMood;
};

/**
 * One row per conversation per day, newest first, instead of one per
 * message: a conversation of seven messages read as a log, not as how
 * someone was doing. The single messages stay one click away.
 */
export function conversationMoods(entries: MoodEntry[]): ConversationMood[] {
  const rows = new Map<string, ConversationMood>();
  const newestFirst = entries.slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  for (const entry of newestFirst) {
    const day = localDay(new Date(entry.created_at));
    const key = `${day}|${entry.conversation_id}`;
    const row = rows.get(key);
    if (row) {
      row.entries.push(entry);
      // Any message may carry the title (an older one, before the conversation was named, may not).
      row.title = row.title ?? entry.conversation_title;
    } else rows.set(key, { key, day, conversationId: entry.conversation_id, title: entry.conversation_title, entries: [entry], mood: null as never });
  }
  const result: ConversationMood[] = [];
  for (const row of rows.values()) {
    const mood = mainMood(row.entries);
    if (mood) result.push({ ...row, mood });
  }
  return result;
}

/** "Good moments": entries shown as okay. */
export const isGoodMoment = (entry: MoodEntry) => shownMood(entry)?.group === "okay";

export type DayMood = { day: string; date: Date; group: MoodGroup | null; count: number };

/**
 * One mood per day for the last ``days`` days, oldest first, for comparing
 * days. A day's mood is its most common group; a mood the user chose
 * counts twice, and a tie goes to the day's latest entry.
 */
export function dailyMoods(entries: MoodEntry[], days = 14, now: Date = new Date()): DayMood[] {
  const byDay = new Map<string, MoodEntry[]>();
  for (const entry of entries) {
    const day = localDay(new Date(entry.created_at));
    byDay.set(day, [...(byDay.get(day) ?? []), entry]);
  }
  const result: DayMood[] = [];
  for (let back = days - 1; back >= 0; back -= 1) {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() - back);
    const day = localDay(date);
    const dayEntries = (byDay.get(day) ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
    const weights = new Map<MoodGroup, number>();
    for (const entry of dayEntries) {
      const shown = shownMood(entry);
      if (shown) weights.set(shown.group, (weights.get(shown.group) ?? 0) + (shown.guess ? 1 : 2));
    }
    let group: MoodGroup | null = null;
    let best = 0;
    // Newest first, so on a tie the latest entry's group is kept.
    for (const entry of dayEntries) {
      const shown = shownMood(entry);
      if (!shown) continue;
      const weight = weights.get(shown.group) ?? 0;
      if (weight > best) {
        best = weight;
        group = shown.group;
      }
    }
    result.push({ day, date, group, count: dayEntries.length });
  }
  return result;
}

/**
 * Whether the last week has looked hard: at least ``minimum`` of its days
 * mostly low. Then the page suggests a next step (support, a group),
 * never a verdict such as "you're in crisis" (CareMirror, §6.1.3, §6.2.2).
 */
/** The two-week strip is shown only once this many of its days have a mood; before that it is mostly dots. */
export const STRIP_MINIMUM_DAYS = 3;

/** Whether the strip says anything yet. */
export const stripWorthShowing = (days: DayMood[]) => days.filter((d) => d.group).length >= STRIP_MINIMUM_DAYS;

/** One day of a month calendar; ``future`` days of the current month have nothing to show yet. */
export type MonthDay = DayMood & { future: boolean };

/**
 * A calendar month (``month`` 0–11) as weeks of seven, Sunday first as on
 * US calendars: each cell a day of that month, or null before the 1st and
 * after the last day.
 */
export function monthCalendar(
  entries: MoodEntry[],
  year: number,
  month: number,
  now: Date = new Date(),
): (MonthDay | null)[][] {
  const byDay = new Map<string, MoodEntry[]>();
  for (const entry of entries) {
    const day = localDay(new Date(entry.created_at));
    byDay.set(day, [...(byDay.get(day) ?? []), entry]);
  }
  const today = localDay(now);
  const cells: (MonthDay | null)[] = Array(new Date(year, month, 1).getDay()).fill(null);
  const length = new Date(year, month + 1, 0).getDate();
  for (let d = 1; d <= length; d += 1) {
    const date = new Date(year, month, d);
    const day = localDay(date);
    const dayEntries = byDay.get(day) ?? [];
    // Day strings sort like dates: a later day than today is still to come.
    cells.push({ day, date, group: mainMood(dayEntries)?.group ?? null, count: dayEntries.length, future: day > today });
  }
  while (cells.length % 7) cells.push(null);
  const weeks: (MonthDay | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

const andList = (parts: string[]) =>
  parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;

/**
 * A month in one plain sentence instead of a chart, counting days, never
 * scoring them: "A mood was noted on 9 days. 6 were mostly doing okay,
 * 2 mostly tired and 1 mostly struggling." (CareMirror, §6.2.2.) The
 * month's name is the heading above it.
 */
export function monthSentence(days: DayMood[]): string {
  const noted = days.filter((d) => d.group);
  if (noted.length === 0) return "Nothing was noted.";
  const opening = `A mood was noted on ${noted.length} ${noted.length === 1 ? "day" : "days"}.`;
  const counts = (["okay", "tired", "low"] as const)
    .map((group) => ({ group, n: noted.filter((d) => d.group === group).length }))
    .filter((c) => c.n > 0);
  if (counts.length === 1) {
    const { group, n } = counts[0];
    const all = n === 1 ? "It was" : n === 2 ? "Both were" : `All ${n} were`;
    return `${opening} ${all} ${DAY_WORD[group]}.`;
  }
  const parts = counts.map(({ group, n }, i) => (i === 0 ? `${n} ${n === 1 ? "was" : "were"} ` : `${n} `) + DAY_WORD[group]);
  return `${opening} ${andList(parts)}.`;
}

export function hardStretch(entries: MoodEntry[], now: Date = new Date(), minimum = 3): boolean {
  return dailyMoods(entries, 7, now).filter((d) => d.group === "low").length >= minimum;
}
