import { describe, expect, it } from "vitest";
import {
  PERSONAL_NOTE,
  PERSONAL_SHORT,
  UNSOURCED_NOTE,
  UNSOURCED_SHORT,
  describeSources,
  earlierNotes,
  formatReviewed,
} from "@/lib/grounding";
import type { KnowledgeCitation } from "@/lib/types";

const cdc: KnowledgeCitation = {
  source_id: "S1",
  title: "About Sleep",
  publisher: "CDC",
  url: "https://www.cdc.gov/sleep/",
  reviewed_at: "2026-10-19T00:00:00",
};
const nhlbi: KnowledgeCitation = {
  ...cdc,
  source_id: "S2",
  title: "Healthy Sleep Habits",
  publisher: "NHLBI",
  url: "https://www.nhlbi.nih.gov/health/sleep",
};

describe("source note", () => {
  it("shows nothing for ordinary chat", () => {
    expect(describeSources({})).toBeNull();
    expect(describeSources({ grounding: "none" })).toBeNull();
    expect(describeSources(undefined)).toBeNull();
  });

  it("names each publisher once for a sourced reply", () => {
    const note = describeSources({ grounding: "sourced", citations: [cdc, { ...cdc, source_id: "S3" }, nhlbi] });
    expect(note?.summary).toBe("From approved sources: CDC, NHLBI");
    // Two chunks of the CDC page (saved before the backend merged them) are one entry.
    expect(note?.citations.map((c) => c.source_id)).toEqual(["S1", "S2"]);
    expect(note?.notes).toEqual([]);
    expect(note?.announcement).toBe("From approved sources: CDC, NHLBI.");
    // Two publishers: each source in the list keeps its own.
    expect(note?.samePublisher).toBe(false);
  });

  it("names a single publisher only once, in the summary", () => {
    const note = describeSources({ grounding: "sourced", citations: [cdc, { ...cdc, source_id: "S3", url: "https://www.cdc.gov/other" }] });
    expect(note?.summary).toBe("From approved sources: CDC");
    expect(note?.citations).toHaveLength(2);
    expect(note?.samePublisher).toBe(true);
  });

  it("adds what the sources do not cover for a partial reply", () => {
    const note = describeSources({
      grounding: "partial",
      citations: [cdc],
      not_covered: "These sources do not cover sleep with back pain.",
    });
    expect(note?.notes).toEqual(["These sources do not cover sleep with back pain."]);
    expect(note?.announcement).toBe("From approved sources: CDC. These sources do not cover sleep with back pain.");
  });

  it("says plainly when no approved source answered", () => {
    const note = describeSources({ grounding: "unsourced", citations: [] });
    expect(note?.summary).toBe("Not from approved sources");
    expect(note?.notes).toEqual([UNSOURCED_NOTE]);
  });

  it("adds the doctor note for personal questions, even without a health topic", () => {
    expect(describeSources({ personal_health_question: true })?.notes).toEqual([PERSONAL_NOTE]);
    expect(describeSources({ grounding: "sourced", citations: [cdc], personal_health_question: true })?.notes).toEqual([
      PERSONAL_NOTE,
    ]);
  });

  it("drops links that are not web pages", () => {
    const note = describeSources({ grounding: "sourced", citations: [{ ...cdc, url: "javascript:alert(1)" }] });
    expect(note?.citations).toEqual([]);
    expect(note?.summary).toBe("Not from approved sources");
  });
});

describe("review date", () => {
  it("keeps the calendar month of a date stored as midnight UTC", () => {
    // In English whatever the browser's language, like the rest of the line.
    expect(formatReviewed("2026-10-01T00:00:00")).toBe("October 2026");
    expect(formatReviewed("2026-10-01T00:00:00Z")).toBe("October 2026");
    expect(formatReviewed(null)).toBe("");
  });
});

describe("personal note with a safety notice", () => {
  it("is left out when the reply already carries the safety notice", () => {
    expect(describeSources({ safety_level: "caution", personal_health_question: true })).toBeNull();
    expect(describeSources({ safety_level: "none", personal_health_question: true })?.notes).toEqual([PERSONAL_NOTE]);
  });
});

describe("repeated cautions", () => {
  const unsourced = { role: "assistant" as const, metadata: { grounding: "unsourced" as const, personal_health_question: true } };
  const user = { role: "user" as const, metadata: {} };

  it("are shown in full once per conversation, then short", () => {
    const messages = [user, unsourced, user, unsourced];
    const before = earlierNotes(messages);
    expect(describeSources(messages[1].metadata, before[1])?.notes).toEqual([UNSOURCED_NOTE, PERSONAL_NOTE]);
    const second = describeSources(messages[3].metadata, before[3]);
    expect(second?.summary).toBe(UNSOURCED_SHORT);
    expect(second?.notes).toEqual([PERSONAL_SHORT]);
    expect(second?.announcement).toBe(`${UNSOURCED_SHORT}. ${PERSONAL_SHORT}`);
  });

  it("are shown in full the first time each one comes up", () => {
    const personalOnly = { role: "assistant" as const, metadata: { personal_health_question: true } };
    const messages = [personalOnly, user, unsourced];
    const before = earlierNotes(messages);
    expect(describeSources(messages[2].metadata, before[2])?.notes).toEqual([UNSOURCED_NOTE, PERSONAL_SHORT]);
  });

  it("never shorten what the sources do not cover", () => {
    const partial = {
      role: "assistant" as const,
      metadata: { grounding: "partial" as const, citations: [cdc], not_covered: "These sources do not cover knees." },
    };
    const before = earlierNotes([partial, partial]);
    expect(describeSources(partial.metadata, before[1])?.notes).toEqual(["These sources do not cover knees."]);
  });
});
