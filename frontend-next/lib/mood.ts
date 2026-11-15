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

const CHOSEN: Record<CheckInMood, { group: MoodGroup; word: string }> = {
  okay: { group: "okay", word: "Doing okay" },
  tired: { group: "tired", word: "Tired" },
  struggling: { group: "low", word: "Struggling" },
};

// The assistant's guesses (backend Affect values).
const GUESSED: Record<string, { group: MoodGroup; word: string }> = {
  positive: { group: "okay", word: "Good" },
  neutral: { group: "okay", word: "Okay" },
  uncertain: { group: "okay", word: "Unsure" },
  tired: { group: "tired", word: "Tired" },
  worried: { group: "low", word: "Worried" },
  sad: { group: "low", word: "Sad" },
  frustrated: { group: "low", word: "Frustrated" },
  angry: { group: "low", word: "Angry" },
};

export const GROUP_EMOJI: Record<MoodGroup, string> = { okay: "🙂", tired: "😴", low: "😞" };

/** The CSS modifier for a group: the same tints as the mood chips. */
export const groupClass = (group: MoodGroup) => (group === "low" ? "struggling" : group);

export type ShownMood = { group: MoodGroup; word: string; guess: boolean };

/** The mood to show for an entry: the user's own choice wins over the guess. */
export function shownMood(entry: MoodEntry): ShownMood | null {
  if (entry.chosen) return { ...CHOSEN[entry.chosen], guess: false };
  const guessed = entry.guessed ? GUESSED[entry.guessed] : undefined;
  return guessed ? { ...guessed, guess: true } : null;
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
export function hardStretch(entries: MoodEntry[], now: Date = new Date(), minimum = 3): boolean {
  return dailyMoods(entries, 7, now).filter((d) => d.group === "low").length >= minimum;
}
