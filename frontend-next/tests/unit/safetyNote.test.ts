import { describe, expect, it } from "vitest";
import { chatSafetyNote, chatSafetyNoteShort, urgentHelp } from "@/lib/safetyNote";

describe("urgentHelp", () => {
  it("lists only the emergency lines, 911 and 988, for the United States", () => {
    const lines = urgentHelp("united_states");
    // The Alzheimer's Association Helpline is support, not an emergency: it is
    // a card under "People to talk with" instead.
    expect(lines.map((l) => l.tel)).toEqual(["tel:911", "tel:988"]);
    for (const line of lines) expect(line.action).toMatch(/^Call /);
    // Only 911 is marked as an emergency (its button is red).
    expect(lines.filter((l) => l.emergency).map((l) => l.tel)).toEqual(["tel:911"]);
  });

  it.each(["other", "prefer_not_to_say", undefined])("lists no numbers for %s", (country) => {
    expect(urgentHelp(country)).toEqual([]);
  });
});

describe("chatSafetyNote", () => {
  it("gives U.S. numbers to people in the United States", () => {
    const note = chatSafetyNote("united_states");
    expect(note).toContain("Not a substitute for professional care.");
    expect(note).toContain("911");
    expect(note).toContain("988");
  });

  it.each(["other", "prefer_not_to_say", undefined, null])("gives no numbers for %s", (country) => {
    const note = chatSafetyNote(country);
    expect(note).toContain("Not a substitute for professional care.");
    expect(note).toContain("local emergency services");
    expect(note).not.toMatch(/\d/);
  });

  it("stays short enough for two lines on a phone", () => {
    for (const country of ["united_states", "other"]) expect(chatSafetyNote(country).length).toBeLessThanOrEqual(90);
  });
});

describe("chatSafetyNoteShort (one line on a phone)", () => {
  it("keeps the U.S. numbers in view", () => {
    const note = chatSafetyNoteShort("united_states");
    expect(note).toContain("Not professional care");
    expect(note).toContain("911");
    expect(note).toContain("988");
  });

  it.each(["other", "prefer_not_to_say", undefined, null])("points to local services for %s", (country) => {
    const note = chatSafetyNoteShort(country);
    expect(note).toContain("Not professional care");
    expect(note).toMatch(/Emergency/);
    expect(note).not.toMatch(/\d/);
  });

  it("is short enough for one line", () => {
    for (const country of ["united_states", "other"]) expect(chatSafetyNoteShort(country).length).toBeLessThanOrEqual(50);
  });
});
