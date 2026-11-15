import { describe, expect, it } from "vitest";
import { dailyMoods, groupClass, hardStretch, isGoodMoment, shownMood } from "@/lib/mood";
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
    expect(shownMood(entry({ guessed: "worried" }))).toEqual({ group: "low", word: "Worried", guess: true });
    expect(shownMood(entry({ guessed: "tired" }))?.group).toBe("tired");
    expect(shownMood(entry({}))).toBeNull();
    expect(groupClass("low")).toBe("struggling");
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

  it("suggests a next step only after several hard days", () => {
    const low = (daysAgo: number) => entry({ created_at: at(daysAgo), chosen: "struggling" });
    expect(hardStretch([low(0), low(1)], now)).toBe(false);
    expect(hardStretch([low(0), low(2), low(5)], now)).toBe(true);
    // Older than a week does not count.
    expect(hardStretch([low(0), low(1), low(9)], now)).toBe(false);
  });
});
