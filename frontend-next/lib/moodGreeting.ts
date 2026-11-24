/**
 * The daily mood check-in: "How are you doing today?", once a day.
 *
 * It is offered on the user's first message of the day (their local day),
 * in whichever saved conversation that is, new or carried on, with the same
 * mood buttons as a caregiver check-in, so anyone can answer with one tap,
 * or skip it. Being asked every time would turn it into a chore (CareMirror,
 * Shi et al. 2026, §6.1.2), so once answered, typed past or skipped, it is
 * not offered again that day.
 *
 * - A new "Talk freely" or Journal conversation: the greeting asks it, with
 *   the buttons under it (`ask_mood`; greeting_asks_mood in
 *   backend/conversation/greeting.py). It counts once a conversation starts
 *   from it; one opened and left without a word does not use it.
 * - Anywhere else: a check-in card under the messages (checkInCard), in an
 *   older conversation carried on today ("Welcome back") or in a new one
 *   whose greeting asked something else.
 *
 * Never in a private session or while Mood tracking is off (the answer would
 * not be kept), not with "Only when needed" follow-up questions (whose
 * greetings ask nothing), and never right under a safety-flagged reply.
 * Remembered in this browser; if storage is unavailable, it is not offered.
 */

import type { PrivacyMode } from "./types";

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

/** Whether the day's mood question may be offered (not yet used today). */
export function moodGreetingDue(now: Date = new Date(), storage: Store | null = store()): boolean {
  if (!storage) return false;
  try {
    return storage.getItem(KEY) !== localDay(now);
  } catch {
    return false;
  }
}

/** Remember that today's question was used: a conversation started from the greeting, or the card was answered, typed past or skipped. */
export function markMoodGreetingShown(now: Date = new Date(), storage: Store | null = store()): void {
  try {
    storage?.setItem(KEY, localDay(now));
  } catch {
    // Not remembered: it may be offered once more today, which is harmless.
  }
}

/** The check-in card's questions (same names in backend/conversation/greeting.py). */
export const WELCOME_BACK_QUESTION = "Welcome back. How are you doing today?";
export const NEW_CONVERSATION_CHECK_IN_QUESTION = "Before we begin, how are you doing today?";

/** Which check-in card to show; also the `mood_source` a tap on it sends. */
export type CheckInCard = "welcome_back" | "new_conversation";

export function checkInCardQuestion(card: CheckInCard): string {
  return card === "welcome_back" ? WELCOME_BACK_QUESTION : NEW_CONVERSATION_CHECK_IN_QUESTION;
}

type CardMessage = {
  role: "user" | "assistant" | "system";
  created_at: string;
  metadata?: { safety_level?: string; pending?: boolean } | null;
};

const dayOf = (iso: string): string | null => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : localDay(date);
};

/**
 * Whether the day's mood question comes on a check-in card, and which one.
 *
 * `messages` are the conversation's (its newest page is enough); none for a
 * new conversation, which instead says whether its greeting asks the
 * question itself. A conversation where the user has already written today
 * gets no card: their first message of the day has gone, and it would
 * interrupt.
 */
export function checkInCard(
  conversation: {
    privacyMode: PrivacyMode | null | undefined;
    /** Not created yet: its greeting is on screen. */
    isNew: boolean;
    /** New conversations: the greeting asks how the user is, with mood buttons under it. */
    greetingAsksMood?: boolean;
    messages?: readonly CardMessage[];
    moodTracking: boolean | undefined;
    followUpFrequency: unknown;
  },
  now: Date = new Date(),
  storage: Store | null = store(),
): CheckInCard | null {
  const { privacyMode, isNew, greetingAsksMood, messages = [], moodTracking, followUpFrequency } = conversation;
  if (privacyMode !== "saved") return null;
  // Not yet known (still loading): not shown rather than flashing.
  if (moodTracking !== true || followUpFrequency === "only_when_needed") return null;
  if (!moodGreetingDue(now, storage)) return null;
  if (isNew) return greetingAsksMood ? null : "new_conversation";
  const today = localDay(now);
  if (messages.some((m) => m.role === "user" && (m.metadata?.pending || dayOf(m.created_at) === today))) {
    return null;
  }
  const last = messages.at(-1);
  if (!last) return "new_conversation";
  // Never stacked on a safety message or a safety-flagged reply.
  if (last.role !== "assistant" || (last.metadata?.safety_level ?? "none") !== "none") return null;
  const lastDay = dayOf(last.created_at);
  if (lastDay === null) return null;
  // YYYY-MM-DD strings compare in date order. One started today without a
  // word from the user (by a game) has today's greeting: not a welcome back.
  return lastDay < today ? "welcome_back" : "new_conversation";
}
