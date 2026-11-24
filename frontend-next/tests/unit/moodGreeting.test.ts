import { describe, expect, it } from "vitest";
import {
  checkInCard,
  checkInCardQuestion,
  localDay,
  markMoodGreetingShown,
  moodGreetingDue,
  NEW_CONVERSATION_CHECK_IN_QUESTION,
  WELCOME_BACK_QUESTION,
} from "@/lib/moodGreeting";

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

describe("daily check-in card, on the first message of the day", () => {
  const today = new Date(2026, 10, 15, 9, 0);
  const yesterday = new Date(2026, 10, 14, 20, 0).toISOString();
  const earlierToday = new Date(2026, 10, 15, 7, 30).toISOString();
  const reply = (created_at: string, metadata = {}) => ({ role: "assistant" as const, created_at, metadata });
  const said = (created_at: string) => ({ role: "user" as const, created_at, metadata: {} });
  const older = {
    privacyMode: "saved" as const,
    isNew: false,
    messages: [said(yesterday), reply(yesterday)],
    moodTracking: true,
    followUpFrequency: "sometimes",
  };
  const fresh = { ...older, isNew: true, messages: undefined, greetingAsksMood: false };

  it("welcomes back in an older saved conversation carried on today", () => {
    expect(checkInCard(older, today, memoryStore())).toBe("welcome_back");
    expect(checkInCardQuestion("welcome_back")).toBe(WELCOME_BACK_QUESTION);
  });

  it("asks in a new conversation whose greeting asked something else, not where the greeting asks it", () => {
    expect(checkInCard(fresh, today, memoryStore())).toBe("new_conversation");
    expect(checkInCardQuestion("new_conversation")).toBe(NEW_CONVERSATION_CHECK_IN_QUESTION);
    expect(checkInCard({ ...fresh, greetingAsksMood: true }, today, memoryStore())).toBeNull();
  });

  it("asks whatever kind of conversation it is", () => {
    // The card has no session type or focus to check: Journal, Information,
    // Planning and "Help caring for someone" all get it.
    expect(checkInCard({ ...older, messages: [reply(yesterday, { subject: "care_recipient" })] }, today, memoryStore())).toBe(
      "welcome_back",
    );
  });

  it("is not a welcome back in a conversation started today without a word from the user", () => {
    const startedByGame = { ...older, messages: [reply(earlierToday, { greeting: true })] };
    expect(checkInCard(startedByGame, today, memoryStore())).toBe("new_conversation");
    expect(checkInCard({ ...older, messages: [] }, today, memoryStore())).toBe("new_conversation");
  });

  it("does not interrupt once the user has written here today", () => {
    const going = { ...older, messages: [said(yesterday), reply(yesterday), said(earlierToday), reply(earlierToday)] };
    expect(checkInCard(going, today, memoryStore())).toBeNull();
    // Being sent right now counts as written.
    const sending = { ...older, messages: [...older.messages, { role: "user" as const, created_at: "", metadata: { pending: true } }] };
    expect(checkInCard(sending, today, memoryStore())).toBeNull();
  });

  it("is offered once a day, shared with the greeting: answered, typed past or skipped", () => {
    const storage = memoryStore();
    markMoodGreetingShown(today, storage);
    expect(checkInCard(older, today, storage)).toBeNull();
    expect(checkInCard(fresh, today, storage)).toBeNull();
    expect(checkInCard(older, new Date(2026, 10, 16, 9, 0), storage)).toBe("welcome_back");
  });

  it("is never stacked on a safety-flagged reply or a safety message", () => {
    const store = memoryStore();
    expect(checkInCard({ ...older, messages: [said(yesterday), reply(yesterday, { safety_level: "urgent" })] }, today, store)).toBeNull();
    expect(checkInCard({ ...older, messages: [said(yesterday), reply(yesterday, { safety_level: "caution" })] }, today, store)).toBeNull();
    const safetyMessage = { role: "system" as const, created_at: yesterday, metadata: {} };
    expect(checkInCard({ ...older, messages: [said(yesterday), safetyMessage] }, today, store)).toBeNull();
    // A message whose reply never came: not now.
    expect(checkInCard({ ...older, messages: [said(yesterday)] }, today, store)).toBeNull();
    // The day's question is still there for the next conversation.
    expect(moodGreetingDue(today, store)).toBe(true);
  });

  it("asks only where the answer is kept, and not with Only when needed questions", () => {
    const store = memoryStore();
    for (const conversation of [older, fresh]) {
      expect(checkInCard({ ...conversation, privacyMode: "ephemeral" }, today, store)).toBeNull();
      expect(checkInCard({ ...conversation, privacyMode: null }, today, store)).toBeNull();
      expect(checkInCard({ ...conversation, moodTracking: false }, today, store)).toBeNull();
      // Not yet known (still loading): not shown rather than flashing.
      expect(checkInCard({ ...conversation, moodTracking: undefined }, today, store)).toBeNull();
      expect(checkInCard({ ...conversation, followUpFrequency: "only_when_needed" }, today, store)).toBeNull();
      expect(checkInCard(conversation, today, null)).toBeNull();
    }
    expect(checkInCard({ ...older, messages: [reply("not a date")] }, today, store)).toBeNull();
  });
});
