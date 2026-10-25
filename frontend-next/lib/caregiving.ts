import type { ChatMessage, ConversationFocus } from "./types";

const CAREGIVER_ROLES = new Set(["caregiver", "both"]);

/** Whether the profile says the user cares for someone ("Someone I care for" or "Both"). */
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
