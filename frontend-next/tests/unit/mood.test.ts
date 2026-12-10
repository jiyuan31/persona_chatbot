import { describe, expect, it } from "vitest";
import { conversationMoods, dailyMoods, groupClass, hardStretch, isGoodMoment, monthCalendar, monthSentence, shownMood, stripWorthShowing } from "@/lib/mood";
import type { MoodEntry } from "@/lib/types";

const now = new Date(2026, 10, 14, 18, 0);
const at = (daysAgo: number, hour = 12) => new Date(2026, 10, 14 - daysAgo, hour, 0).toISOString();
const entry = (fields: Partial<MoodEntry>): MoodEntry => ({
  id: Math.random().toString(),
  conversation_id: "c",
  conversation_title: null,
  created_at: at(0),
  chosen: null,
  chosen_source: null,
  guessed: null,
  user_words: null,
  ...fields,
});

describe("mood page", () => {
  it("shows the user's own choice over the guess", () => {
    expect(shownMood(entry({ chosen: "okay", guessed: "sad" }))).toEqual({ group: "okay", word: "Doing okay", guess: false });
    // One vocabulary: a guess uses the check-in words, and says how the message sounded.
    expect(shownMood(entry({ guessed: "worried" }))).toEqual({
      group: "low",
      word: "Struggling",
      guess: true,
      sounded: "worried",
    });
    expect(shownMood(entry({ guessed: "tired" }))?.group).toBe("tired");
    expect(shownMood(entry({}))).toBeNull();
    expect(groupClass("low")).toBe("struggling");
  });

  it("does not let a message with no feeling outweigh one that showed a feeling", () => {
    // Found on the live site: "I keep worrying about my sister's health", then
    // a neutral question in the same chat, read as "Doing okay" (a tie, the
    // question newer).
    const worries = [
      entry({ created_at: at(0, 14), guessed: "worried", conversation_title: "Worries" }),
      entry({ created_at: at(0, 15), guessed: "neutral", conversation_title: "Worries" }),
    ];
    expect(conversationMoods(worries)[0].mood.group).toBe("low");
    expect(dailyMoods(worries, 1, now)[0].group).toBe("low");
    expect(monthCalendar(worries, 2026, 10, now).flat().find((d) => d?.day === "2026-11-14")?.group).toBe("low");
    // Nothing but small talk is still doing okay; a positive message still counts as okay.
    expect(dailyMoods([entry({ guessed: "neutral" }), entry({ guessed: "uncertain" })], 1, now)[0].group).toBe("okay");
    expect(
      dailyMoods([entry({ created_at: at(0, 9), guessed: "worried" }), entry({ created_at: at(0, 10), guessed: "positive" })], 1, now)[0].group,
    ).toBe("okay");
  });

  it("finds good moments", () => {
    expect(isGoodMoment(entry({ guessed: "positive" }))).toBe(true);
    expect(isGoodMoment(entry({ chosen: "okay", guessed: "sad" }))).toBe(true);
    expect(isGoodMoment(entry({ chosen: "struggling" }))).toBe(false);
  });

  it("gives each day one mood, oldest day first, with chosen moods counting double", () => {
    const days = dailyMoods(
      [
        // Three low guesses (3) outweigh one chosen okay (2).
        entry({ created_at: at(0, 9), guessed: "sad" }),
        entry({ created_at: at(0, 10), guessed: "worried" }),
        entry({ created_at: at(0, 11), chosen: "okay" }),
        entry({ created_at: at(0, 12), guessed: "frustrated" }),
        entry({ created_at: at(2), guessed: "tired" }),
      ],
      3,
      now,
    );
    expect(days.map((d) => d.group)).toEqual(["tired", null, "low"]);
    // Two guesses of low (1 + 1) against one chosen okay (2): a tie goes to the latest entry.
    const tie = dailyMoods(
      [entry({ created_at: at(0, 9), guessed: "sad" }), entry({ created_at: at(0, 20), chosen: "okay" })],
      1,
      now,
    );
    expect(tie[0].group).toBe("okay");
  });

  it("shows one row per conversation per day, with its main mood", () => {
    const rows = conversationMoods([
      entry({ conversation_id: "lunch", conversation_title: "Helping mum eat lunch", created_at: at(0, 9), guessed: "sad" }),
      entry({ conversation_id: "lunch", created_at: at(0, 10), guessed: "worried" }),
      entry({ conversation_id: "lunch", created_at: at(0, 11), chosen: "tired" }),
      entry({ conversation_id: "walk", created_at: at(0, 15), chosen: "okay" }),
      // The same conversation on another day is another row.
      entry({ conversation_id: "lunch", created_at: at(1), guessed: "positive" }),
    ]);
    expect(rows.map((r) => [r.conversationId, r.entries.length, r.mood.word, r.mood.guess])).toEqual([
      ["walk", 1, "Doing okay", false],
      // Two low guesses (2) against one chosen tired (2): the tie goes to the latest, the chosen "Tired".
      ["lunch", 3, "Tired", false],
      ["lunch", 1, "Doing okay", true],
    ]);
    expect(rows[1].title).toBe("Helping mum eat lunch");
  });

  it("shows the two-week strip only once a few days have a mood", () => {
    const one = dailyMoods([entry({ chosen: "okay" })], 14, now);
    expect(stripWorthShowing(one)).toBe(false);
    const three = dailyMoods(
      [entry({ created_at: at(0), chosen: "okay" }), entry({ created_at: at(3), chosen: "tired" }), entry({ created_at: at(6), guessed: "sad" })],
      14,
      now,
    );
    expect(stripWorthShowing(three)).toBe(true);
  });

  it("suggests a next step only after several hard days", () => {
    const low = (daysAgo: number) => entry({ created_at: at(daysAgo), chosen: "struggling" });
    expect(hardStretch([low(0), low(1)], now)).toBe(false);
    expect(hardStretch([low(0), low(2), low(5)], now)).toBe(true);
    // Older than a week does not count.
    expect(hardStretch([low(0), low(1), low(9)], now)).toBe(false);
  });
});

describe("month view", () => {
  it("lays November 2026 out in weeks, Sunday first, with later days marked as still to come", () => {
    const weeks = monthCalendar([entry({ created_at: at(3), guessed: "tired" })], 2026, 10, now);
    // 1 November 2026 is a Sunday: no blank cells before it; 30 days fill five weeks.
    expect(weeks).toHaveLength(5);
    expect(weeks[0][0]?.day).toBe("2026-11-01");
    expect(weeks.flat().filter(Boolean)).toHaveLength(30);
    const days = weeks.flat().filter((d) => d !== null);
    expect(days.find((d) => d.day === "2026-11-11")?.group).toBe("tired");
    expect(days.find((d) => d.day === "2026-11-14")?.future).toBe(false);
    expect(days.find((d) => d.day === "2026-11-15")?.future).toBe(true);
  });

  it("pads a month that starts mid-week", () => {
    // 1 October 2026 is a Thursday: four blank cells first.
    const weeks = monthCalendar([], 2026, 9, now);
    expect(weeks[0].slice(0, 4)).toEqual([null, null, null, null]);
    expect(weeks[0][4]?.day).toBe("2026-10-01");
    expect(weeks.every((w) => w.length === 7)).toBe(true);
  });

  it("says a month in one plain sentence, counting days", () => {
    const day = (group: "okay" | "tired" | "low" | null) => ({ day: "", date: now, group, count: 1 });
    expect(monthSentence([day(null)])).toBe("Nothing was noted.");
    expect(monthSentence([day("okay"), day(null)])).toBe("A mood was noted on 1 day. It was mostly doing okay.");
    expect(monthSentence([day("okay"), day("okay")])).toBe("A mood was noted on 2 days. Both were mostly doing okay.");
    expect(monthSentence([day("low"), day("low"), day("low")])).toBe("A mood was noted on 3 days. All 3 were mostly struggling.");
    expect(monthSentence([day("okay"), day("okay"), day("tired"), day("low")])).toBe(
      "A mood was noted on 4 days. 2 were mostly doing okay, 1 mostly tired and 1 mostly struggling.",
    );
  });
});