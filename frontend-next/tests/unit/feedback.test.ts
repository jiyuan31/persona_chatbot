import { describe, expect, it } from "vitest";
import { FEEDBACK_REASONS, canRate } from "@/lib/feedback";
import type { ChatMessage } from "@/lib/types";

const SAVED = "3f2b8c1e-6a4d-4e9b-9c1a-2d7e5f8a9b0c";

const message = (over: Partial<ChatMessage> = {}): ChatMessage => ({
  id: SAVED,
  role: "assistant",
  content: "That sounds tiring.",
  created_at: "2026-10-30T10:00:00Z",
  metadata: {},
  ...over,
});

describe("canRate", () => {
  it("allows a saved assistant reply", () => {
    expect(canRate(message())).toBe(true);
  });

  it("refuses the user's messages, greetings and unfinished replies", () => {
    expect(canRate(message({ role: "user" }))).toBe(false);
    expect(canRate(message({ metadata: { greeting: true } }))).toBe(false);
    expect(canRate(message({ metadata: { streaming: true } }))).toBe(false);
    // Shown before the server saved it: a temporary id, not a UUID.
    expect(canRate(message({ id: "temp-123-reply" }))).toBe(false);
  });
});

it("offers the same reason codes as the backend", () => {
  expect(FEEDBACK_REASONS.map((r) => r.code)).toEqual([
    "not_helpful",
    "repeated",
    "too_long",
    "unwanted_advice",
    "misunderstood",
    "health_info_wrong",
    "other",
  ]);
});
