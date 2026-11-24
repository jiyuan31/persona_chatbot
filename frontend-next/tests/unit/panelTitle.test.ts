import { describe, expect, it } from "vitest";
import { unstartedTitle } from "@/lib/panelTitle";

describe("unstartedTitle", () => {
  it("welcomes the user back when the start screen offers Continue", () => {
    expect(unstartedTitle({ choosing: true, offersContinue: true, sessionType: "talk", focus: "self" })).toBe(
      "Welcome back",
    );
  });

  it("says New conversation on the start screen they asked for", () => {
    expect(unstartedTitle({ choosing: true, offersContinue: false, sessionType: "talk", focus: "self" })).toBe(
      "New conversation",
    );
  });

  it("names the chosen kind before the first message", () => {
    expect(unstartedTitle({ choosing: false, offersContinue: true, sessionType: "talk", focus: "self" })).toBe(
      "Talk freely",
    );
    expect(unstartedTitle({ choosing: false, offersContinue: false, sessionType: "journal", focus: "self" })).toBe(
      "Reflect on my day",
    );
    expect(unstartedTitle({ choosing: false, offersContinue: false, sessionType: "talk", focus: "care" })).toBe(
      "Help caring for someone",
    );
  });
});
