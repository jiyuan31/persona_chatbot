import { describe, expect, it } from "vitest";
import {
  asksHowCaregiverIs,
  CHECK_IN_MOOD_OPTIONS,
  conversationAboutLabel,
  isCaregiver,
  moodNoteKind,
} from "@/lib/caregiving";
import type { ChatMessage, MessageMetadata } from "@/lib/types";

const reply = (metadata: MessageMetadata): ChatMessage =>
  ({ id: Math.random().toString(), role: "assistant", content: "…", metadata }) as ChatMessage;
const user = (): ChatMessage => ({ id: "u", role: "user", content: "…", metadata: {} }) as ChatMessage;

describe("caregiver mode interface", () => {
  it("knows who is a caregiver", () => {
    expect(isCaregiver({ caregiver_role: "caregiver" })).toBe(true);
    expect(isCaregiver({ caregiver_role: "both" })).toBe(true);
    expect(isCaregiver({ caregiver_role: "self" })).toBe(false);
    expect(isCaregiver(null)).toBe(false);
  });

  it("offers mood buttons only after a check-in question", () => {
    expect(asksHowCaregiverIs(reply({ caregiver_check_in: "question" }))).toBe(true);
    // A warm statement asks nothing, so there is nothing to answer.
    expect(asksHowCaregiverIs(reply({ caregiver_check_in: "statement" }))).toBe(false);
    expect(asksHowCaregiverIs(reply({}))).toBe(false);
    expect(asksHowCaregiverIs(user())).toBe(false);
    expect(asksHowCaregiverIs(undefined)).toBe(false);
    // The moods match the backend's CHECK_IN_MOODS.
    expect(CHECK_IN_MOOD_OPTIONS.map((o) => o.mood)).toEqual(["okay", "tired", "struggling"]);
    // Each chip shows an emoji, but the sent sentence is plain words.
    for (const o of CHECK_IN_MOOD_OPTIONS) {
      expect(o.emoji).toBeTruthy();
      expect(o.text).not.toContain(o.emoji);
    }
  });

  it("says what is recorded in every saved conversation", () => {
    expect(moodNoteKind("saved", "journal", "self")).toBe("journal");
    expect(moodNoteKind("saved", "talk", "care")).toBe("care");
    expect(moodNoteKind("saved", "talk", "self")).toBe("general");
    expect(moodNoteKind("saved", "information", "self")).toBe("general");
    expect(moodNoteKind("saved", "plan", "self")).toBe("general");
    // Private sessions never note mood.
    expect(moodNoteKind("ephemeral", "talk", "care")).toBeNull();
    expect(moodNoteKind("ephemeral", "journal", "self")).toBeNull();
  });

  it("labels a Help caring for someone conversation", () => {
    expect(conversationAboutLabel("care", [])).toBe("Caring for someone");
    expect(conversationAboutLabel("care", [reply({ subject: "self" })])).toBe("Caring for someone");
  });

  it("otherwise follows the latest reply's subject", () => {
    expect(conversationAboutLabel("self", [reply({ subject: "care_recipient" })])).toBe(
      "About the person you care for",
    );
    expect(conversationAboutLabel("self", [reply({ subject: "care_recipient" }), user(), reply({ subject: "both" })])).toBe(
      "About you and the person you care for",
    );
    expect(conversationAboutLabel("self", [reply({ subject: "care_recipient" }), reply({ subject: "self" })])).toBeNull();
  });

  it("shows nothing for the greeting, an empty conversation or a non-caregiver", () => {
    expect(conversationAboutLabel("self", [reply({ greeting: true, subject: "care_recipient" })])).toBeNull();
    expect(conversationAboutLabel(undefined, undefined)).toBeNull();
  });
});
