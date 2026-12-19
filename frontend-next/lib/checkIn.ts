import type { CheckInFeeling, CheckInMood, MoodCheckIn, MoodEntry } from "./types";

/**
 * The Mood check-in's six feelings (backend/mood/check_ins.py FEELINGS), in
 * the order shown: the good ones first. Not Senior Support's six: Tired, as
 * in the chat's mood buttons, instead of Calm. `mood` is where each one falls
 * among Your mood's three groups (doing okay, tired, struggling), so
 * check-ins colour its calendar beside the moods from conversations.
 */
export const FEELINGS: { value: CheckInFeeling; label: string; emoji: string; mood: CheckInMood }[] = [
  { value: "happy", label: "Happy", emoji: "😊", mood: "okay" },
  { value: "okay", label: "Okay", emoji: "🙂", mood: "okay" },
  { value: "tired", label: "Tired", emoji: "😴", mood: "tired" },
  { value: "worried", label: "Worried", emoji: "😟", mood: "struggling" },
  { value: "sad", label: "Sad", emoji: "😢", mood: "struggling" },
  { value: "lonely", label: "Lonely", emoji: "😔", mood: "struggling" },
];

export const NOTE_LENGTH = 500;

export const feelingOf = (value: CheckInFeeling) => FEELINGS.find((f) => f.value === value) ?? FEELINGS[1];

/** A check-in's id among Your mood's entries, which are otherwise replies. */
export const CHECK_IN_ENTRY_PREFIX = "check-in:";

/**
 * Check-ins as Your mood entries, for its two-week strip, month calendar
 * and "hard stretch" note (lib/mood.ts), which then count them as moods the
 * user chose. Not for its list by conversation: they have no conversation.
 */
export function checkInEntries(checkIns: MoodCheckIn[]): MoodEntry[] {
  return checkIns.map((c) => ({
    id: `${CHECK_IN_ENTRY_PREFIX}${c.id}`,
    conversation_id: "",
    conversation_title: null,
    created_at: c.created_at,
    chosen: feelingOf(c.feeling).mood,
    chosen_source: "check_in",
    guessed: null,
    user_words: c.note,
  }));
}

/** The newest check-in made on the local day `day` ("2026-12-08"), if any. */
export function latestOn(checkIns: MoodCheckIn[], day: string, localDay: (d: Date) => string): MoodCheckIn | null {
  return checkIns.find((c) => localDay(new Date(c.created_at)) === day) ?? null;
}

/**
 * The newest answer on the local day `day` to Chat's daily "How are you doing
 * today?" (a mood button under the greeting or a check-in card), which Your
 * mood lists with `chosen_source` "greeting". A caregiver check-in ("How are
 * you holding up?") or a correction made on Your mood is not that answer.
 */
export function chatAnswerOn(entries: MoodEntry[], day: string, localDay: (d: Date) => string): MoodEntry | null {
  let newest: MoodEntry | null = null;
  for (const e of entries) {
    if (e.chosen_source !== "greeting" || !e.chosen || localDay(new Date(e.created_at)) !== day) continue;
    if (!newest || new Date(e.created_at) > new Date(newest.created_at)) newest = e;
  }
  return newest;
}

/** Today's mood on the Check-in page: made there, or answered in Chat. */
export type TodayAnswer = { kind: "check-in"; checkIn: MoodCheckIn } | { kind: "chat"; entry: MoodEntry };

/**
 * The newer of the day's check-in and its answer in Chat, so the day's mood
 * is asked once, wherever the person answers it: after answering in Chat,
 * the Check-in page shows that answer instead of asking again (and Chat
 * doesn't ask after a check-in here, lib/moodGreeting.ts).
 */
export function todaysAnswer(
  checkIns: MoodCheckIn[],
  entries: MoodEntry[],
  day: string,
  localDay: (d: Date) => string,
): TodayAnswer | null {
  const checkIn = latestOn(checkIns, day, localDay);
  const chat = chatAnswerOn(entries, day, localDay);
  if (checkIn && (!chat || new Date(checkIn.created_at) >= new Date(chat.created_at))) return { kind: "check-in", checkIn };
  return chat ? { kind: "chat", entry: chat } : null;
}
