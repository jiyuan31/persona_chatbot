import { beforeEach, describe, expect, it } from "vitest";
import { doneToday, localDate, markDoneToday } from "@/lib/dailyPuzzle";

describe("daily puzzle", () => {
  beforeEach(() => localStorage.clear());

  it("uses the player's own date", () => {
    expect(localDate(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(localDate(new Date(2026, 11, 31, 0, 1))).toBe("2026-12-31");
  });

  it("is done for today only", () => {
    const monday = new Date(2026, 10, 23, 10);
    const tuesday = new Date(2026, 10, 24, 9);
    expect(doneToday(monday)).toBe(false);
    markDoneToday(monday);
    expect(doneToday(monday)).toBe(true);
    expect(doneToday(tuesday)).toBe(false);
  });
});
