// Today's puzzle (backend/games/plugins/daily_puzzle): which day it is for
// the player, and whether they have done today's on this device. Storage can
// throw, so every access is wrapped; without it the card simply never says
// "done", which is harmless.

export const DAILY_PUZZLE_ID = "daily_puzzle";
const DONE_KEY = "dailyPuzzle:done";

/** The player's own date, YYYY-MM-DD: the puzzle changes at their midnight. */
export function localDate(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function doneToday(now: Date = new Date()): boolean {
  try {
    return localStorage.getItem(DONE_KEY) === localDate(now);
  } catch {
    return false;
  }
}

export function markDoneToday(now: Date = new Date()) {
  try {
    localStorage.setItem(DONE_KEY, localDate(now));
  } catch {
    /* ignore */
  }
}
