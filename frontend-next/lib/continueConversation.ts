import { parseUtc } from "./dates";
import type { ConversationSummary } from "./types";

/** Older than this, starting fresh is the better default. */
export const CONTINUE_WITHIN_DAYS = 7;

function lastActivity(c: ConversationSummary): number {
  const t = parseUtc(c.last_message_at ?? c.updated_at).getTime();
  return Number.isNaN(t) ? 0 : t;
}

/**
 * The conversation the start screen offers to continue ("Continue … ·
 * Yesterday"), or null: the most recently active saved conversation, if it
 * was active in the last week. Private sessions are deleted, so there is
 * nothing to continue. One card only: a list would repeat the sidebar.
 */
export function continueCandidate(
  rows: ConversationSummary[],
  now = new Date(),
): ConversationSummary | null {
  const cutoff = now.getTime() - CONTINUE_WITHIN_DAYS * 86_400_000;
  let best: ConversationSummary | null = null;
  for (const c of rows) {
    if (c.status !== "active" || c.privacy_mode === "ephemeral" || c.message_count === 0) continue;
    const at = lastActivity(c);
    if (at < cutoff) continue;
    if (!best || at > lastActivity(best)) best = c;
  }
  return best;
}
