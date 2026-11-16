import { describe, expect, it } from "vitest";
import {
  APP_FEEDBACK_AREAS,
  APP_FEEDBACK_KINDS,
  FEEDBACK_REASONS,
  appFeedbackAreaLabel,
  appFeedbackLabel,
  canRate,
  feedbackChoicesFrom,
  reportProblemHref,
} from "@/lib/feedback";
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

describe("Send feedback labels", () => {
  it("has the backend's kinds and areas, each once", () => {
    expect(APP_FEEDBACK_KINDS.map((k) => k.code)).toEqual(["problem", "suggestion"]);
    const areas = APP_FEEDBACK_AREAS.map((a) => a.code);
    expect(new Set(areas).size).toBe(areas.length);
    expect(areas).toContain("other");
  });

  it("names a kind and an area, and nothing for no area", () => {
    expect(appFeedbackLabel("problem")).toBe("Something went wrong");
    expect(appFeedbackAreaLabel("groups")).toBe("Support and resources");
    expect(appFeedbackAreaLabel(null)).toBeNull();
  });
});

describe("Report a problem", () => {
  it("opens Send feedback at Something went wrong, with the part of the app chosen", () => {
    const href = reportProblemHref("reminders");
    expect(href.startsWith("/chat/feedback?")).toBe(true);
    expect(feedbackChoicesFrom(href.slice(href.indexOf("?")))).toEqual({ kind: "problem", area: "reminders" });
  });

  it("leaves out choices the form does not offer", () => {
    expect(feedbackChoicesFrom("?kind=complaint&area=billing")).toEqual({});
    expect(feedbackChoicesFrom("?area=games")).toEqual({ area: "games" });
    expect(feedbackChoicesFrom("")).toEqual({});
  });
});