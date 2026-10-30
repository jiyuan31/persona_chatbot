import type { ChatMessage, FeedbackReason } from "./types";

/** Same codes and labels as backend/feedback/schemas.py. */
export const FEEDBACK_REASONS: { code: FeedbackReason; label: string }[] = [
  { code: "not_helpful", label: "Not helpful" },
  { code: "repeated", label: "Repeated itself" },
  { code: "too_long", label: "Too long" },
  { code: "unwanted_advice", label: "Advice I didn't ask for" },
  { code: "misunderstood", label: "Didn't understand me" },
  { code: "health_info_wrong", label: "Health info seemed wrong" },
  { code: "other", label: "Something else" },
];

export const MAXIMUM_COMMENT_LENGTH = 500;

const SAVED_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Only a finished, saved reply can be rated: not the greeting, a reply still
 * being written, or one shown before the server saved it (temporary id).
 */
export function canRate(m: ChatMessage): boolean {
  const meta = m.metadata ?? {};
  return m.role === "assistant" && !meta.greeting && !meta.streaming && !meta.pending && SAVED_ID.test(m.id);
}
