import { describe, expect, it } from "vitest";
import { splitSentences } from "@/components/PageIntro";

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
