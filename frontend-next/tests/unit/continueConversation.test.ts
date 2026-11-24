import { describe, expect, it } from "vitest";
import { continueCandidate } from "@/lib/continueConversation";
import {
  announceNewConversation,
  clearNewConversationRequest,
  newConversationRequested,
} from "@/lib/newConversation";
import type { ConversationSummary } from "@/lib/types";

const now = new Date("2026-11-24T15:00:00Z");

function row(id: string, lastMessageAt: string, extra: Partial<ConversationSummary> = {}): ConversationSummary {
  return {
    id,
    title: null,
    preview: null,
    updated_at: lastMessageAt,
    message_count: 4,
    status: "active",
    created_at: lastMessageAt,
    last_message_at: lastMessageAt,
    privacy_mode: "saved",
    ...extra,
  };
}

describe("continueCandidate", () => {
  it("offers the most recently active saved conversation", () => {
    const rows = [row("older", "2026-11-22T10:00:00Z"), row("newest", "2026-11-23T20:00:00Z")];
    expect(continueCandidate(rows, now)?.id).toBe("newest");
  });

  it("offers nothing older than a week", () => {
    expect(continueCandidate([row("stale", "2026-11-10T10:00:00Z")], now)).toBeNull();
  });

  it("skips private, archived and empty conversations", () => {
    const rows = [
      row("private", "2026-11-24T14:00:00Z", { privacy_mode: "ephemeral" }),
      row("archived", "2026-11-24T13:00:00Z", { status: "archived" }),
      row("empty", "2026-11-24T12:00:00Z", { message_count: 0 }),
      row("saved", "2026-11-23T09:00:00Z"),
    ];
    expect(continueCandidate(rows, now)?.id).toBe("saved");
  });

  it("offers nothing without conversations", () => {
    expect(continueCandidate([], now)).toBeNull();
  });

  it("reads times without an offset as UTC", () => {
    expect(continueCandidate([row("sqlite", "2026-11-24T14:00:00")], now)?.id).toBe("sqlite");
  });
});

describe("new conversation request", () => {
  it("is set by a New conversation click and cleared once read", () => {
    clearNewConversationRequest();
    expect(newConversationRequested()).toBe(false);
    announceNewConversation();
    expect(newConversationRequested()).toBe(true);
    clearNewConversationRequest();
    expect(newConversationRequested()).toBe(false);
  });
});
