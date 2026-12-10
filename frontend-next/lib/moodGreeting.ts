/**
 * The daily mood check-in: "How are you doing today?", once a day.
 *
 * It is offered on the user's first message of the day (their local day),
 * in whichever saved conversation that is, new or carried on, with the same
 * mood buttons as a caregiver check-in, so anyone can answer with one tap,
 * or skip it. Being asked every time would turn it into a chore (CareMirror,
 * Shi et al. 2026, §6.1.2), so once answered, typed past or skipped, it is
 * not offered again that day. A Mood check-in that day (app/chat/check-in)
 * counts as the answer too.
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

import type { CheckInFrequency, PrivacyMode } from "./types";

const KEY = "mood-greeting-shown";
// The user's "How often should I ask how you're doing?" choice, copied from
// the server's memory settings so a new conversation's greeting can decide
// before those settings have loaded.
const FREQUENCY_KEY = "check-in-frequency";

/**
 * Days from one asking to the next, by the user's check-in frequency (Wellbeing
 * › Your mood); null never asks. "A few times a week" is every third day.
 */
export const CHECK_IN_EVERY_DAYS: Record<CheckInFrequency, number | null> = {
  daily: 1,
  few_times_a_week: 3,
  on_request: null,
};

export const CHECK_IN_FREQUENCIES = Object.keys(CHECK_IN_EVERY_DAYS) as CheckInFrequency[];

/** The choices on the Your mood page. */
export const CHECK_IN_FREQUENCY_OPTIONS: { value: CheckInFrequency; label: string; description: string }[] = [
  { value: "daily", label: "Every day", description: "Once a day, the first time you write." },
  { value: "few_times_a_week", label: "A few times a week", description: "About every third day." },
  {
    value: "on_request",
    label: "Only when I bring it up",
    description: "I won’t ask. You can tell me how you feel at any time.",
  },
];

function asFrequency(value: unknown): CheckInFrequency {
  return CHECK_IN_FREQUENCIES.includes(value as CheckInFrequency) ? (value as CheckInFrequency) : "daily";
}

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

/** The check-in frequency last seen in the user's settings; daily if never seen. */
export function rememberedCheckInFrequency(storage: Store | null = store()): CheckInFrequency {
  try {
    return asFrequency(storage?.getItem(FREQUENCY_KEY));
  } catch {
    return "daily";
  }
}

/** Keep the user's check-in frequency for the next greeting (see FREQUENCY_KEY). */
export function rememberCheckInFrequency(frequency: unknown, storage: Store | null = store()): void {
  try {
    storage?.setItem(FREQUENCY_KEY, asFrequency(frequency));
  } catch {
    // Not kept: the next greeting may use the previous choice once, which is harmless.
  }
}

/** Whole local days from one YYYY-MM-DD to another. */
function daysBetween(from: string, to: string): number {
  const [fy, fm, fd] = from.split("-").map(Number);
  const [ty, tm, td] = to.split("-").map(Number);
  return Math.round((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000);
}

/**
 * Whether the mood question may be offered: not used today, and, with "A few
 * times a week", not in the last two days either. Never with "Only when I
 * bring it up". `frequency` defaults to the one remembered from the settings.
 */
export function moodGreetingDue(
  now: Date = new Date(),
  storage: Store | null = store(),
  frequency: CheckInFrequency = rememberedCheckInFrequency(storage),
): boolean {
  if (!storage) return false;
  const every = CHECK_IN_EVERY_DAYS[asFrequency(frequency)];
  if (every === null) return false;
  try {
    const last = storage.getItem(KEY);
    if (!last || !/^\d{4}-\d{2}-\d{2}$/.test(last)) return true;
    return daysBetween(last, localDay(now)) >= every;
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
  metadata?: { safety_level?: string; pending?: boolean; topic?: string } | null;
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
    /** New conversations: it opens on a topic ("Feeling lonely"), whose greeting asks about it. */
    topicStart?: boolean;
    messages?: readonly CardMessage[];
    moodTracking: boolean | undefined;
    followUpFrequency: unknown;
    /** The user's check-in frequency from their settings; undefined while loading. */
    checkInFrequency?: CheckInFrequency;
  },
  now: Date = new Date(),
  storage: Store | null = store(),
): CheckInCard | null {
  const {
    privacyMode,
    isNew,
    greetingAsksMood,
    topicStart,
    messages = [],
    moodTracking,
    followUpFrequency,
    checkInFrequency,
  } = conversation;
  if (privacyMode !== "saved") return null;
  // Not yet known (still loading): not shown rather than flashing.
  if (moodTracking !== true || followUpFrequency === "only_when_needed") return null;
  if (!moodGreetingDue(now, storage, checkInFrequency ?? rememberedCheckInFrequency(storage))) return null;
  // A topic's greeting asks about it ("Feeling lonely"): "how are you doing
  // today?" straight after would be clumsy. The day's question comes in the
  // next ordinary conversation.
  if (isNew) return greetingAsksMood || topicStart ? null : "new_conversation";
  if (messages[0]?.metadata?.topic && !messages.some((m) => m.role === "user")) return null;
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
