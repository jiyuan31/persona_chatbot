import { describe, expect, it } from "vitest";
import { introLines, splitSentences } from "@/components/PageIntro";

describe("introLines", () => {
  it("keeps an intro that fits on one line whole", () => {
    expect(introLines("How you’ve felt this month and last. Only you can see this.")).toEqual([
      "How you’ve felt this month and last. Only you can see this.",
    ]);
  });

  it("starts each sentence on its own line when the intro is longer", () => {
    expect(
      introLines(
        "Things I remember about you and use when we talk. Correct or forget any of them.",
      ),
    ).toEqual(["Things I remember about you and use when we talk.", "Correct or forget any of them."]);
  });
});

describe("splitSentences", () => {
  it("starts each sentence on its own line", () => {
    expect(
      splitSentences(
        "Help from people and organizations outside this app. They are run by others, and we don’t tell them anything about you.",
      ),
    ).toEqual([
      "Help from people and organizations outside this app.",
      "They are run by others, and we don’t tell them anything about you.",
    ]);
  });

  it("keeps a single sentence whole", () => {
    expect(splitSentences("Text size and contrast.")).toEqual(["Text size and contrast."]);
  });

  it("does not split inside a sentence", () => {
    expect(splitSentences("Call 911 or your local number, e.g. 112. Then wait.")).toEqual([
      "Call 911 or your local number, e.g. 112.",
      "Then wait.",
    ]);
  });
});
