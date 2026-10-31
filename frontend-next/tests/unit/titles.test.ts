import { describe, expect, it } from "vitest";
import { APP_LOCALE } from "@/lib/dates";
import { displayTitle } from "@/lib/titles";

const NOW = new Date(2026, 9, 27, 15, 0);
// Dates are always in the app's English format, never the browser's language.
const day = (iso: string) =>
  new Intl.DateTimeFormat(APP_LOCALE, { day: "numeric", month: "long" }).format(new Date(`${iso}Z`));
const dayYear = (iso: string) =>
  new Intl.DateTimeFormat(APP_LOCALE, { day: "numeric", month: "long", year: "numeric" }).format(new Date(`${iso}Z`));

describe("displayTitle", () => {
  it("labels an untitled conversation with what the user chose and the day", () => {
    expect(
      displayTitle({ title: null, session_type: "talk", focus: "care", created_at: "2026-10-27T13:29:00", updated_at: "2026-10-27T14:00:00" }, NOW),
    ).toBe(`Help caring for someone · ${day("2026-10-27T13:29:00")}`);
    expect(
      displayTitle({ title: null, session_type: "journal", focus: "self", created_at: "2026-10-20T09:00:00", updated_at: "2026-10-20T09:00:00" }, NOW),
    ).toBe(`Reflect on my day · ${day("2026-10-20T09:00:00")}`);
  });

  it("adds the year for other years and copes with older records", () => {
    expect(
      displayTitle({ title: "  ", created_at: null, updated_at: "2025-03-03T09:00:00" }, NOW),
    ).toBe(`Conversation · ${dayYear("2025-03-03T09:00:00")}`);
  });

  it("uses English dates whatever the browser language", () => {
    expect(
      displayTitle({ title: null, session_type: "talk", created_at: "2026-10-27T13:29:00", updated_at: "2026-10-27T13:29:00" }, NOW),
    ).toBe("Talk freely · 27 October");
  });

  it("keeps a title the user typed", () => {
    expect(
      displayTitle({ title: "Family visits", session_type: "talk", created_at: "2026-10-27T13:29:00", updated_at: "2026-10-27T13:29:00" }, NOW),
    ).toBe("Family visits");
  });
});
