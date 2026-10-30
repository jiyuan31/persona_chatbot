import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { dateGroup, groupByDate } from "@/lib/dates";
import { keys } from "@/lib/queryKeys";
import { foundMessage, matchingSummaries } from "@/lib/search";
import type { JournalEntry } from "@/lib/types";

// Wednesday 18 October 2026, mid-morning local time.
const now = new Date(2026, 9, 18, 10, 30);
const at = (day: number, hour = 9) => new Date(2026, 9, day, hour).toISOString();

describe("date headings", () => {
  it("goes by calendar day", () => {
    expect(dateGroup(at(18, 0), now)).toBe("Today");
    expect(dateGroup(at(17, 23), now)).toBe("Yesterday");
    expect(dateGroup(at(12), now)).toBe("Last 7 days");
    expect(dateGroup(at(11), now)).toBe("Last 30 days");
    expect(dateGroup(new Date(2026, 8, 19, 9).toISOString(), now)).toBe("Last 30 days"); // 29 days ago
    expect(dateGroup(new Date(2026, 8, 18, 9).toISOString(), now)).toBe("Older"); // 30 days ago
    expect(dateGroup(new Date(2026, 8, 1).toISOString(), now)).toBe("Older");
    expect(dateGroup(null, now)).toBe("Older");
  });

  it("keeps the list order and leaves out empty headings", () => {
    const rows = [
      { id: "a", when: at(18) },
      { id: "b", when: at(18, 8) },
      { id: "c", when: at(10) },
      { id: "d", when: new Date(2025, 0, 1).toISOString() },
    ];
    const groups = groupByDate(rows, (r) => r.when, now);
    expect(groups.map((g) => [g.label, g.items.map((r) => r.id)])).toEqual([
      ["Today", ["a", "b"]],
      ["Last 30 days", ["c"]],
      ["Older", ["d"]],
    ]);
  });
});

describe("saved summary search", () => {
  const entry = (id: string, title: string | null, summary: string | null): JournalEntry => ({
    id,
    conversation_id: null,
    kind: "summary",
    title,
    summary,
    transcript: "assistant: remember your tablets",
    created_at: "2026-10-01T00:00:00",
  });
  const entries = [
    entry("a", "Mum's routine", "She takes her TABLETS   after breakfast."),
    entry("b", "Garden plans", "Tomatoes and roses this spring."),
    entry("c", null, null),
  ];

  it("matches the title or summary, ignoring case and spacing", () => {
    expect(matchingSummaries(entries, "tablets after").map((e) => e.id)).toEqual(["a"]);
    expect(matchingSummaries(entries, "garden").map((e) => e.id)).toEqual(["b"]);
    expect(matchingSummaries(entries, "  ROSES ").map((e) => e.id)).toEqual(["b"]);
  });

  it("does not search the kept transcript, and an empty search shows everything", () => {
    expect(matchingSummaries(entries, "remember your")).toEqual([]);
    expect(matchingSummaries(entries, "   ")).toEqual(entries);
  });

  it("says what was found", () => {
    expect(foundMessage(1, "conversation", "conversations")).toBe("1 conversation found.");
    expect(foundMessage(3, "saved summary", "saved summaries")).toBe("3 saved summaries found.");
    expect(foundMessage(0, "saved summary", "saved summaries")).toBe("Nothing found.");
  });
});

describe("conversation search", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sends the words as q, encoded, and leaves it out when empty", async () => {
    const fetch = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(JSON.stringify({ conversations: [] }), { status: 200 }));
    await api.listConversations(0, "active", 20, "Mum's tablets & pills");
    await api.listConversations(0, "active", 20);
    expect(String(fetch.mock.calls[0][0])).toBe(
      "/api/conversations?offset=0&limit=20&status=active&q=Mum's%20tablets%20%26%20pills",
    );
    expect(String(fetch.mock.calls[1][0])).toBe("/api/conversations?offset=0&limit=20&status=active");
  });

  it("caches each search apart, under the list prefix", () => {
    expect(keys.list("active", "tablets")).not.toEqual(keys.list("active"));
    expect(keys.list("active", "tablets")[0]).toBe(keys.lists[0]);
  });
});
