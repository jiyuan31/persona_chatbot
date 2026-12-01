import { describe, expect, it } from "vitest";
import { queriesFor } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { Questionnaire, QuestionnaireResult } from "@/lib/types";
import {
  checkInSnoozed,
  checkInToOffer,
  dueCount,
  dueLine,
  intervalWords,
  meterBands,
  meterPosition,
  questionnaireMeta,
  shownQuestionnaires,
  snoozeCheckIn,
  snoozeDays,
  snoozeUntil,
  wellbeingCurrent,
} from "@/lib/wellbeing";

function memoryStore(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return {
    data,
    getItem: (key: string) => data[key] ?? null,
    setItem: (key: string, value: string) => {
      data[key] = value;
    },
  };
}

function questionnaire(overrides: Partial<Questionnaire> = {}): Questionnaire {
  return {
    id: "phq4",
    title: "Stress and mood",
    about: "Four questions.",
    sections: [{ prompt: "Over the last 2 weeks…", items: ["a", "b", "c", "d"] }],
    options: [{ label: "Not at all", value: 0 }],
    every_days: 14,
    citation: "PHQ-4",
    follow_up_only: false,
    minutes: 1,
    score_min: 0,
    score_max: 12,
    bands: [
      { key: "none", label: "Little", tone: "good", low: 0, high: 2 },
      { key: "mild", label: "Some", tone: "mild", low: 3, high: 5 },
      { key: "moderate", label: "A fair amount", tone: "concern", low: 6, high: 8 },
      { key: "severe", label: "A lot", tone: "concern", low: 9, high: 12 },
    ],
    last: null,
    due: true,
    next_due: null,
    ...overrides,
  };
}

const result: QuestionnaireResult = {
  id: "r1",
  questionnaire: "phq4",
  created_at: "2026-11-20T10:00:00Z",
  total: 2,
  subscores: {},
  band: "none",
  band_label: "Little",
  tone: "good",
  summary: "Fine.",
  support: false,
  follow_up: null,
  highlights: [],
};

describe("wellbeing check-ins", () => {
  it("says how long each one takes and how often it is suggested", () => {
    expect(intervalWords(14)).toBe("every 2 weeks");
    expect(intervalWords(30)).toBe("about once a month");
    expect(intervalWords(90)).toBe("every 3 months");
    expect(intervalWords(null)).toBeNull();
    expect(questionnaireMeta(questionnaire())).toBe("4 questions · about 1 minute");
    expect(questionnaireMeta(questionnaire({ minutes: 2, sections: [{ prompt: "", items: ["x"] }] }))).toBe(
      "1 question · about 2 minutes",
    );
  });

  it("says when one is suggested next", () => {
    expect(dueLine(questionnaire())).toBe("Not answered yet");
    expect(dueLine(questionnaire({ last: result }))).toBe("Suggested again now");
    expect(dueLine(questionnaire({ last: result, due: false, next_due: "2026-12-04T10:00:00Z" }))).toMatch(
      // The app's dates are en-GB (lib/dates.ts).
      /^Next suggested 4 December$/,
    );
  });

  it("shows a follow-up only once it is suggested or answered, and counts what is due", () => {
    const followUp = questionnaire({ id: "gad7", follow_up_only: true, due: false, every_days: null });
    expect(shownQuestionnaires([questionnaire(), followUp]).map((q) => q.id)).toEqual(["phq4"]);
    expect(shownQuestionnaires([{ ...followUp, due: true }]).map((q) => q.id)).toEqual(["gad7"]);
    expect(dueCount([questionnaire(), questionnaire({ due: false }), { ...followUp, due: true }])).toBe(2);
  });

  it("offers a suggested follow-up on the start screen first, then the first one due", () => {
    const followUp = questionnaire({ id: "gad7", follow_up_only: true, every_days: null });
    const tils = questionnaire({ id: "tils" });
    expect(checkInToOffer([questionnaire({ due: false }), tils, followUp])?.id).toBe("gad7");
    expect(checkInToOffer([questionnaire({ due: false }), tils])?.id).toBe("tils");
    expect(checkInToOffer([questionnaire({ due: false })])).toBeNull();
  });

  it("places a total on the meter among its bands", () => {
    const q = questionnaire();
    expect(meterPosition(q, 0)).toBe(0);
    expect(meterPosition(q, 6)).toBe(50);
    expect(meterPosition(q, 12)).toBe(100);
    const widths = meterBands(q).map((b) => Math.round(b.width));
    // 13 possible totals: 3, 3, 3 and 4 of them.
    expect(widths).toEqual([23, 23, 23, 31]);
    // Bands that come from single items (the caregiver scale) draw no meter.
    expect(meterBands(questionnaire({ bands: [{ key: "met", label: "Met", tone: "good", low: null, high: null }] })))
      .toEqual([]);
  });

  it("marks the Wellbeing tile on both of its tabs", () => {
    expect(wellbeingCurrent("/chat/wellbeing")).toBe("page");
    expect(wellbeingCurrent("/chat/mood")).toBe("true");
    expect(wellbeingCurrent("/chat/memories")).toBeUndefined();
  });

  it("pauses the start screen's card until the check-in would next be suggested", () => {
    expect(snoozeDays({ every_days: 14 })).toBe(14);
    expect(snoozeDays({ every_days: 30 })).toBe(30);
    // A follow-up (GAD-7) has no interval of its own.
    expect(snoozeDays({ every_days: null })).toBe(14);

    const monday = new Date(2026, 10, 30, 9, 0);
    // Today counts as the first day: 14 days end on the 13th day after.
    expect(snoozeUntil(14, monday)).toBe("2026-12-13");
    expect(snoozeUntil(1, monday)).toBe("2026-11-30");

    const store = memoryStore();
    expect(checkInSnoozed(monday, store)).toBe(false);
    snoozeCheckIn(questionnaire({ every_days: 14 }), monday, store);
    expect(checkInSnoozed(monday, store)).toBe(true);
    expect(checkInSnoozed(new Date(2026, 11, 13, 23, 0), store)).toBe(true);
    expect(checkInSnoozed(new Date(2026, 11, 14, 8, 0), store)).toBe(false);
  });

  it("reads a day-only snooze from the earlier version as that day alone", () => {
    const store = memoryStore({ "wellbeing-check-in-snoozed": "2026-11-30" });
    expect(checkInSnoozed(new Date(2026, 10, 30, 20, 0), store)).toBe(true);
    expect(checkInSnoozed(new Date(2026, 11, 1, 8, 0), store)).toBe(false);
  });

  it("shows the card when storage is unavailable", () => {
    const broken = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(checkInSnoozed(new Date(), broken)).toBe(false);
    expect(() => snoozeCheckIn(questionnaire(), new Date(), broken)).not.toThrow();
    expect(checkInSnoozed(new Date(), null)).toBe(false);
  });

  it("prefetches the page's data, not a conversation called wellbeing or mood", () => {
    expect(queriesFor("/chat/wellbeing").map((q) => q.queryKey)).toEqual([keys.wellbeing]);
    expect(queriesFor("/chat/mood").map((q) => q.queryKey)).toEqual([keys.memories]);
  });
});
