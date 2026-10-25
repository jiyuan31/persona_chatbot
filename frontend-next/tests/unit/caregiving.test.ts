import { describe, expect, it } from "vitest";
import { conversationAboutLabel, isCaregiver } from "@/lib/caregiving";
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
