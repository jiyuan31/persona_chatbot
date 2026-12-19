import { describe, expect, it } from "vitest";
import {
  CHECK_IN_ENTRY_PREFIX,
  chatAnswerOn,
  checkInEntries,
  FEELINGS,
  feelingOf,
  latestOn,
  todaysAnswer,
} from "@/lib/checkIn";
import { dailyMoods, shownMood } from "@/lib/mood";
import { localDay } from "@/lib/moodGreeting";
import type { MoodCheckIn, MoodEntry } from "@/lib/types";

const chatMood = (
  chosen: MoodEntry["chosen"],
  created_at: string,
  chosen_source: MoodEntry["chosen_source"] = "greeting",
): MoodEntry => ({
  id: `reply-${created_at}`,
  conversation_id: "c1",
  conversation_title: null,
  created_at,
  chosen,
  chosen_source,
  guessed: null,
  user_words: null,
});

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

  it("finds today's answer to Chat's daily mood question, not a caregiver check-in or a correction", () => {
    const entries = [
      chatMood("tired", "2026-12-08T09:00:00"),
      chatMood("struggling", "2026-12-08T11:00:00", "check_in"),
      chatMood("okay", "2026-12-08T12:00:00", "correction"),
      chatMood(null, "2026-12-08T13:00:00", null),
      chatMood("okay", "2026-12-07T20:00:00"),
    ];
    expect(chatAnswerOn(entries, "2026-12-08", localDay)?.chosen).toBe("tired");
    expect(chatAnswerOn(entries, "2026-12-09", localDay)).toBeNull();
  });

  it("shows a mood answered in Chat today instead of asking again", () => {
    const answer = todaysAnswer([], [chatMood("struggling", "2026-12-08T09:00:00")], "2026-12-08", localDay);
    expect(answer?.kind).toBe("chat");
    expect(todaysAnswer([], [], "2026-12-08", localDay)).toBeNull();
  });

  it("shows whichever answer today is newer", () => {
    const morningChat = [chatMood("tired", "2026-12-08T09:00:00")];
    const laterCheckIn = [checkIn("happy", "2026-12-08T15:00:00")];
    expect(todaysAnswer(laterCheckIn, morningChat, "2026-12-08", localDay)?.kind).toBe("check-in");
    const earlierCheckIn = [checkIn("happy", "2026-12-08T08:00:00")];
    expect(todaysAnswer(earlierCheckIn, morningChat, "2026-12-08", localDay)?.kind).toBe("chat");
    // Yesterday's chat answer does not stand in for today.
    expect(todaysAnswer([], [chatMood("okay", "2026-12-07T09:00:00")], "2026-12-08", localDay)).toBeNull();
  });
});
