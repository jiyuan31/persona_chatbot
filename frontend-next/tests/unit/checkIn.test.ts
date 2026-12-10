import { describe, expect, it } from "vitest";
import { CHECK_IN_ENTRY_PREFIX, checkInEntries, FEELINGS, feelingOf, latestOn } from "@/lib/checkIn";
import { dailyMoods, shownMood } from "@/lib/mood";
import { localDay } from "@/lib/moodGreeting";
import type { MoodCheckIn } from "@/lib/types";

const checkIn = (feeling: MoodCheckIn["feeling"], created_at: string, note: string | null = null): MoodCheckIn => ({
  id: `${feeling}-${created_at}`,
  feeling,
  note,
  created_at,
});

describe("Mood check-in", () => {
  it("offers the six feelings, the good ones first", () => {
    expect(FEELINGS.map((f) => f.label)).toEqual(["Happy", "Okay", "Tired", "Worried", "Sad", "Lonely"]);
  });

  it("counts happy and okay as doing okay, tired as tired, and worried, sad and lonely as struggling", () => {
    const groups = FEELINGS.map((f) => shownMood(checkInEntries([checkIn(f.value, "2026-12-08T10:00:00Z")])[0])?.group);
    expect(groups).toEqual(["okay", "okay", "tired", "low", "low", "low"]);
  });

  it("turns check-ins into moods the user chose, for the calendar", () => {
    const [entry] = checkInEntries([checkIn("lonely", "2026-12-08T10:00:00Z", "Quiet day")]);
    expect(entry.id.startsWith(CHECK_IN_ENTRY_PREFIX)).toBe(true);
    expect(entry.chosen).toBe("struggling");
    expect(entry.chosen_source).toBe("check_in");
    expect(shownMood(entry)?.guess).toBe(false);
    const days = dailyMoods([entry], 14, new Date("2026-12-09T12:00:00Z"));
    expect(days.filter((d) => d.group)).toHaveLength(1);
  });

  it("finds today's newest check-in", () => {
    const list = [checkIn("tired", "2026-12-08T15:00:00"), checkIn("sad", "2026-12-08T09:00:00")];
    expect(latestOn(list, "2026-12-08", localDay)?.feeling).toBe("tired");
    expect(latestOn(list, "2026-12-09", localDay)).toBeNull();
    expect(feelingOf("worried").emoji).toBe("😟");
  });
});
