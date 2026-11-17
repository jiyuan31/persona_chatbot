import type { ChatMessage, CheckInMood, ConversationFocus, PrivacyMode, SessionType } from "./types";

/**
 * One-tap answers to a caregiver check-in question. `text` is the message
 * sent, so the conversation reads naturally; `mood` tells the backend this
 * is a mood the user chose (backend/gmmar/caregiving.py, CHECK_IN_MOODS).
 */
export const CHECK_IN_MOOD_OPTIONS: { mood: CheckInMood; label: string; emoji: string; text: string }[] = [
  { mood: "okay", label: "Doing okay", emoji: "🙂", text: "I’m doing okay." },
  { mood: "tired", label: "Tired", emoji: "😴", text: "I’m tired." },
  { mood: "struggling", label: "Struggling", emoji: "😞", text: "I’m struggling." },
];

/** Whether a reply asked the caregiver how they are, so the mood buttons follow it. */
export function asksHowCaregiverIs(message: ChatMessage | undefined): boolean {
  return message?.role === "assistant" && message.metadata?.caregiver_check_in === "question";
}

/**
 * Which note the conversation banner adds about mood tracking, if any.
 * Every saved conversation notes mood, so each says so: journals in their
 * own note, "Help caring for someone" conversations with the caregiver
 * support offer, and the rest with the general one. Private sessions never
 * note mood, so they get none.
 */
export function moodNoteKind(
  mode: PrivacyMode,
  sessionType: SessionType,
  focus: ConversationFocus,
): "journal" | "care" | "general" | null {
  if (mode !== "saved") return null;
  if (sessionType === "journal") return "journal";
  if (focus === "care") return "care";
  return "general";
}

const CAREGIVER_ROLES = new Set(["caregiver", "both"]);

/** Whether the profile says the user cares for someone ("Me and someone I care for";
    "both" is an old answer the backend now reads as "caregiver"). */
export function isCaregiver(profileValues: Record<string, unknown> | null | undefined): boolean {
  return CAREGIVER_ROLES.has(String(profileValues?.caregiver_role));
}

/**
 * The small label under the conversation title saying who it is about.
 * A "Help caring for someone" conversation always says so; otherwise the
 * latest reply's subject (caregivers only) decides, and nothing is shown
 * when it is about the user.
 */
export function conversationAboutLabel(
  focus: ConversationFocus | undefined,
  messages: ChatMessage[] | undefined,
): string | null {
  if (focus === "care") return "Caring for someone";
  const lastReply = messages?.filter((m) => m.role === "assistant" && !m.metadata?.greeting).at(-1);
  switch (lastReply?.metadata?.subject) {
    case "care_recipient":
      return "About the person you care for";
    case "both":
      return "About you and the person you care for";
    default:
      return null;
  }
}
