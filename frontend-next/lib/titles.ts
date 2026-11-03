import { CARE_LABEL, SESSION_LABELS } from "@/components/SessionStart";
import { formatDay } from "./dates";
import type { ConversationSummary } from "./types";

type Titled = Pick<ConversationSummary, "title" | "session_type" | "focus" | "created_at" | "updated_at">;

/**
 * The title shown for a conversation: the short topic the server gave it
 * after the first message with a topic ("Knee pain on walks"), or the one
 * the user typed when renaming it. Until then, and for private sessions,
 * it is what they chose to do and the day it started ("Help caring for
 * someone · 27 October").
 */
export function displayTitle(c: Titled, now = new Date()): string {
  const title = c.title?.trim();
  if (title) return title;
  const label =
    c.focus === "care" ? CARE_LABEL : c.session_type ? SESSION_LABELS[c.session_type] : "Conversation";
  const day = formatDay(c.created_at ?? c.updated_at, now);
  return day ? `${label} · ${day}` : label;
}
