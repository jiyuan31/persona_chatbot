import { parseUtc } from "./dates";
import type { ChatMessage, KnowledgeCitation, MessageMetadata } from "./types";

export const UNSOURCED_NOTE =
  "I couldn't find this in my approved health sources. Please check it with your doctor, pharmacist or an official health website.";
// Worded to fit questions about the user and about someone else ("my friend John").
export const PERSONAL_NOTE =
  "This is general information, not medical advice for a particular person. A doctor or pharmacist can say what is right in this case.";
// After the first time in a conversation, the same caution in a few words:
// repeated in full under every reply, it stops being read.
export const UNSOURCED_SHORT = "Not from approved sources · check with your doctor or pharmacist";
export const PERSONAL_SHORT = "General information, not medical advice.";

export type SourceNote = {
  status: "sourced" | "partial" | "unsourced" | null;
  /** One line shown under the reply, e.g. "From approved sources: CDC". */
  summary: string | null;
  citations: KnowledgeCitation[];
  /**
   * Every listed source has the same publisher, already named in the
   * summary: the list then gives only each source's title and review date
   * (the long name twice in a row, the second time after the title, said
   * nothing new). With several publishers, each source keeps its own.
   */
  samePublisher: boolean;
  /** Plain-language limits of the answer, shown below the summary. */
  notes: string[];
  /** Read out after the reply by the live region. */
  announcement: string;
};

/** Only links to web pages are shown; anything else is dropped. */
function isWebUrl(url: string): boolean {
  try {
    const { protocol } = new URL(url);
    return protocol === "https:" || protocol === "http:";
  } catch {
    return false;
  }
}

// A review date is a calendar date ("2026-10-01", stored as midnight UTC),
// not a moment: formatting it in local time would show 30 September in the
// Americas. So it is always formatted in UTC. In English, like the rest of
// the line ("Reviewed October 2026", not "Reviewed 2026年10月").
const reviewedFormat = new Intl.DateTimeFormat("en", { month: "long", year: "numeric", timeZone: "UTC" });

/** One entry per page: replies saved before the backend merged a document's chunks list it once per chunk. */
function uniqueByUrl(citations: KnowledgeCitation[]): KnowledgeCitation[] {
  const seen = new Set<string>();
  return citations.filter((c) => !seen.has(c.url) && Boolean(seen.add(c.url)));
}

/** "October 2026", or "" when the source has no review date. */
export function formatReviewed(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = parseUtc(iso);
  return Number.isNaN(d.getTime()) ? "" : reviewedFormat.format(d);
}

/**
 * What to show about a reply's sources and limits; null when there is nothing.
 * `shownBefore`: notes earlier replies in the conversation already showed in
 * full (see `earlierNotes`); those come out short.
 */
export function describeSources(
  metadata: MessageMetadata | undefined,
  shownBefore: ReadonlySet<string> = new Set(),
): SourceNote | null {
  if (!metadata) return null;
  const grounding = metadata.grounding;
  const status = grounding === "sourced" || grounding === "partial" || grounding === "unsourced" ? grounding : null;
  const citations = status === "unsourced" ? [] : uniqueByUrl((metadata.citations ?? []).filter((c) => isWebUrl(c.url)));
  const notes: string[] = [];
  let summary: string | null = null;
  const publishers = [...new Set(citations.map((c) => c.publisher))];

  if (status && citations.length) {
    summary = `From approved sources: ${publishers.join(", ")}`;
    if (status === "partial" && metadata.not_covered) notes.push(metadata.not_covered);
  } else if (status && shownBefore.has(UNSOURCED_NOTE)) {
    summary = UNSOURCED_SHORT;
  } else if (status) {
    summary = "Not from approved sources";
    notes.push(UNSOURCED_NOTE);
  }
  // A safety-flagged reply already opens with "talk to a professional".
  const flagged = Boolean(metadata.safety_level) && metadata.safety_level !== "none";
  if (metadata.personal_health_question && !flagged) {
    notes.push(shownBefore.has(PERSONAL_NOTE) ? PERSONAL_SHORT : PERSONAL_NOTE);
  }

  if (!summary && !notes.length) return null;
  return {
    status,
    summary,
    citations,
    samePublisher: publishers.length === 1,
    notes,
    announcement: [summary && `${summary}.`, ...notes].filter(Boolean).join(" "),
  };
}

/**
 * For each message, the notes the replies before it showed in full, for
 * `describeSources`: each caution is shown in full once per conversation
 * (once per loaded page of it), then short.
 */
export function earlierNotes(messages: Pick<ChatMessage, "role" | "metadata">[]): ReadonlySet<string>[] {
  const shown = new Set<string>();
  return messages.map((m) => {
    const before = new Set(shown);
    if (m.role === "assistant") describeSources(m.metadata, before)?.notes.forEach((n) => shown.add(n));
    return before;
  });
}
