import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { dateGroup, groupByDate } from "@/lib/dates";
import { parseDateSearch } from "@/lib/dateSearch";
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
    // Past 30 days, one heading per month.
    expect(dateGroup(new Date(2026, 8, 18, 9).toISOString(), now)).toBe("September 2026"); // 30 days ago
    expect(dateGroup(new Date(2026, 8, 1).toISOString(), now)).toBe("September 2026");
    expect(dateGroup(new Date(2025, 11, 31).toISOString(), now)).toBe("December 2025");
    expect(dateGroup(null, now)).toBe("Older");
  });

  it("keeps the list order and leaves out empty headings", () => {
    const rows = [
      { id: "a", when: at(18) },
      { id: "b", when: at(18, 8) },
      { id: "c", when: at(10) },
      { id: "d", when: new Date(2026, 7, 20).toISOString() },
      { id: "e", when: new Date(2026, 7, 2).toISOString() },
      { id: "f", when: new Date(2025, 0, 1).toISOString() },
    ];
    const groups = groupByDate(rows, (r) => r.when, now);
    expect(groups.map((g) => [g.label, g.items.map((r) => r.id)])).toEqual([
      ["Today", ["a", "b"]],
      ["Last 30 days", ["c"]],
      ["August 2026", ["d", "e"]],
      ["January 2025", ["f"]],
    ]);
  });
});

describe("finding a conversation by date", () => {
  // Sunday 18 October 2026.
  const range = (text: string) => {
    const r = parseDateSearch(text, now);
    return r && [r.since.toDateString(), r.until.toDateString()];
  };
  const days = (from: Date, to: Date) => [from.toDateString(), to.toDateString()];

  it("understands today, yesterday, weeks and months", () => {
    expect(range("today")).toEqual(days(new Date(2026, 9, 18), new Date(2026, 9, 19)));
    expect(range(" Yesterday ")).toEqual(days(new Date(2026, 9, 17), new Date(2026, 9, 18)));
    // Weeks start on Monday (the 12th).
    expect(range("this week")).toEqual(days(new Date(2026, 9, 12), new Date(2026, 9, 19)));
    expect(range("last week")).toEqual(days(new Date(2026, 9, 5), new Date(2026, 9, 12)));
    expect(range("this month")).toEqual(days(new Date(2026, 9, 1), new Date(2026, 10, 1)));
    expect(range("last month")).toEqual(days(new Date(2026, 8, 1), new Date(2026, 9, 1)));
  });

  it("understands a weekday as the latest one", () => {
    expect(range("monday")).toEqual(days(new Date(2026, 9, 12), new Date(2026, 9, 13)));
    expect(range("Wednesday")).toEqual(days(new Date(2026, 9, 14), new Date(2026, 9, 15)));
    expect(range("sunday")).toEqual(days(new Date(2026, 9, 18), new Date(2026, 9, 19))); // today
  });

  it("understands a month, the latest one without a year", () => {
    expect(range("September")).toEqual(days(new Date(2026, 8, 1), new Date(2026, 9, 1)));
    // December has not come yet this year: last year's.
    expect(range("december")).toEqual(days(new Date(2025, 11, 1), new Date(2026, 0, 1)));
    expect(range("Nov 2025")).toEqual(days(new Date(2025, 10, 1), new Date(2025, 11, 1)));
  });

  it("understands a day, either way round, with or without a year", () => {
    const third = days(new Date(2026, 9, 3), new Date(2026, 9, 4));
    expect(range("3 October")).toEqual(third);
    expect(range("October 3")).toEqual(third);
    expect(range("3rd Oct")).toEqual(third);
    expect(range("Oct 3, 2026")).toEqual(third);
    // Not yet this year: last year's.
    expect(range("25 December")).toEqual(days(new Date(2025, 11, 25), new Date(2025, 11, 26)));
  });

  it("leaves everything else to the word search", () => {
    expect(parseDateSearch("tablets", now)).toBeNull();
    expect(parseDateSearch("may I ask", now)).toBeNull();
    expect(parseDateSearch("nov", now)).toBeNull(); // a short month needs a day or year
    expect(parseDateSearch("31 February", now)).toBeNull();
    expect(parseDateSearch("", now)).toBeNull();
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

  it("sends a date as a range instead of words", async () => {
    const fetch = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(JSON.stringify({ conversations: [] }), { status: 200 }));
    await api.listConversations(0, "active", 20, "yesterday");
    const url = new URL(String(fetch.mock.calls[0][0]), "http://localhost");
    expect(url.searchParams.has("q")).toBe(false);
    const since = new Date(url.searchParams.get("since")!);
    const until = new Date(url.searchParams.get("until")!);
    expect(until.getTime() - since.getTime()).toBe(24 * 60 * 60 * 1000);
  });

  it("caches each search apart, under the list prefix", () => {
    expect(keys.list("active", "tablets")).not.toEqual(keys.list("active"));
    expect(keys.list("active", "tablets")[0]).toBe(keys.lists[0]);
  });
});
