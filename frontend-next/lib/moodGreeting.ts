/**
 * Mood buttons under the "Talk freely" greeting, at most once a day.
 *
 * The greeting asks "How are you doing today?" and offers the same mood
 * buttons as a caregiver check-in, so anyone can answer with one tap. Being
 * asked every time would turn it into a chore (CareMirror, Shi et al. 2026,
 * §6.1.2), so it is offered on the first new conversation of the day only.
 * It counts once a conversation starts from it; one opened and left without
 * a word, or a private session (moods are not noted there), does not use it.
 * Remembered in this browser; if storage is unavailable, it is not offered.
 */

const KEY = "mood-greeting-shown";

/** The local date as YYYY-MM-DD. */
export function localDay(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

type Store = Pick<Storage, "getItem" | "setItem">;

function store(): Store | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** Whether the mood greeting may be offered today (not yet shown today). */
export function moodGreetingDue(now: Date = new Date(), storage: Store | null = store()): boolean {
  if (!storage) return false;
  try {
    return storage.getItem(KEY) !== localDay(now);
  } catch {
    return false;
  }
}

/** Remember that a conversation started from today's mood greeting. */
export function markMoodGreetingShown(now: Date = new Date(), storage: Store | null = store()): void {
  try {
    storage?.setItem(KEY, localDay(now));
  } catch {
    // Not remembered: it may be offered once more today, which is harmless.
  }
}
