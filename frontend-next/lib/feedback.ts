import type { AppFeedbackArea, AppFeedbackKind, ChatMessage, FeedbackReason } from "./types";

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

/** Send feedback: same codes and labels as backend/feedback/schemas.py. */
export const APP_FEEDBACK_KINDS: { code: AppFeedbackKind; label: string; description: string }[] = [
  { code: "problem", label: "Something went wrong", description: "Something didn’t work, or was hard to use." },
  { code: "suggestion", label: "An idea or suggestion", description: "Something you’d like added or changed." },
];

export const APP_FEEDBACK_AREAS: { code: AppFeedbackArea; label: string }[] = [
  { code: "conversations", label: "Conversations" },
  { code: "memories", label: "Memories" },
  { code: "reminders", label: "Reminders" },
  { code: "games", label: "Games" },
  { code: "groups", label: "Support and resources" },
  { code: "summaries", label: "Summaries" },
  { code: "settings", label: "About you and Settings" },
  { code: "text_and_voice", label: "Text and voice" },
  { code: "account", label: "Account and signing in" },
  { code: "other", label: "Something else" },
];

export const MAXIMUM_APP_FEEDBACK_LENGTH = 2000;

export function appFeedbackLabel(kind: AppFeedbackKind): string {
  return APP_FEEDBACK_KINDS.find((k) => k.code === kind)?.label ?? kind;
}

export function appFeedbackAreaLabel(area: AppFeedbackArea | null): string | null {
  return area ? (APP_FEEDBACK_AREAS.find((a) => a.code === area)?.label ?? null) : null;
}

/** Send feedback opened at "Something went wrong", with the part of the app
    already chosen: the "Report a problem" link beside an error
    (components/ReportProblem.tsx). */
export function reportProblemHref(area: AppFeedbackArea): string {
  return `/chat/feedback?kind=problem&area=${area}`;
}

/** What a link to Send feedback chose (reportProblemHref). Anything the
    form does not offer is left out, so the form keeps its own default. */
export function feedbackChoicesFrom(search: string): { kind?: AppFeedbackKind; area?: AppFeedbackArea } {
  const params = new URLSearchParams(search);
  const kind = APP_FEEDBACK_KINDS.find((k) => k.code === params.get("kind"))?.code;
  const area = APP_FEEDBACK_AREAS.find((a) => a.code === params.get("area"))?.code;
  return { ...(kind && { kind }), ...(area && { area }) };
}
