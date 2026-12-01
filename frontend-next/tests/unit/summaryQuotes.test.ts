import { describe, expect, it } from "vitest";
import { summaryParts, userQuotes } from "@/lib/summaryQuotes";

describe("the user's own words in a summary", () => {
  it("splits quoted words from the assistant's text, marks included", () => {
    expect(summaryParts("You said you felt “completely worn out” after lunch.")).toEqual([
      { text: "You said you felt ", own: false },
      { text: "“completely worn out”", own: true },
      { text: " after lunch.", own: false },
    ]);
  });

  it("treats quotes the user typed with straight marks as theirs too", () => {
    expect(userQuotes('You wrote "I need a break" and “thank you”.')).toEqual(["I need a break", "thank you"]);
  });

  it("leaves a summary without quotes as one plain part", () => {
    expect(summaryParts("You talked about your day.")).toEqual([{ text: "You talked about your day.", own: false }]);
    expect(userQuotes("You talked about your day.")).toEqual([]);
    expect(summaryParts("")).toEqual([]);
  });

  it("ignores empty or unclosed quotes", () => {
    expect(userQuotes("A “” gap and an “unclosed quote.")).toEqual([]);
  });
});
