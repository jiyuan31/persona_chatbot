import { CARE_LABEL, SESSION_LABELS } from "@/components/SessionStart";
import type { ConversationFocus, SessionType } from "./types";

/**
 * The heading of a conversation that has not started yet. It names where the
 * user is, and is "New conversation" only right after they asked for one:
 * beside the sidebar's "New conversation" button, the same words read as a
 * step still to take.
 *
 * - The start screen offering "Continue …": "Welcome back".
 * - The start screen otherwise: "New conversation".
 * - A kind chosen, no message yet: that kind ("Talk freely",
 *   "Help caring for someone"). After the first message the conversation's
 *   own title follows ("Talk freely · 24 November", lib/titles.ts).
 */
export function unstartedTitle({
  choosing,
  offersContinue,
  sessionType,
  focus,
}: {
  choosing: boolean;
  offersContinue: boolean;
  sessionType: SessionType;
  focus: ConversationFocus;
}): string {
  if (choosing) return offersContinue ? "Welcome back" : "New conversation";
  return focus === "care" ? CARE_LABEL : SESSION_LABELS[sessionType];
}
