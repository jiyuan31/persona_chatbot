import { describe, expect, it } from "vitest";
import { localDay, markMoodGreetingShown, moodGreetingDue } from "@/lib/moodGreeting";

const memoryStore = () => {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
  };
};

describe("mood greeting, at most once a day", () => {
  const morning = new Date(2026, 10, 14, 9, 0);
  const evening = new Date(2026, 10, 14, 21, 0);
  const nextDay = new Date(2026, 10, 15, 8, 0);

  it("is offered until it has been shown today", () => {
    const storage = memoryStore();
    expect(moodGreetingDue(morning, storage)).toBe(true);
    markMoodGreetingShown(morning, storage);
    expect(moodGreetingDue(evening, storage)).toBe(false);
    expect(moodGreetingDue(nextDay, storage)).toBe(true);
  });

  it("uses the local date", () => {
    expect(localDay(morning)).toBe("2026-11-14");
  });

  it("is not offered when storage is unavailable", () => {
    expect(moodGreetingDue(morning, null)).toBe(false);
    const broken = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(moodGreetingDue(morning, broken)).toBe(false);
    expect(() => markMoodGreetingShown(morning, broken)).not.toThrow();
  });
});
