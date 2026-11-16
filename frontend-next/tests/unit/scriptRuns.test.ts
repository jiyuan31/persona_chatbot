import { describe, expect, it } from "vitest";
import { chineseRuns } from "@/lib/scriptRuns";

describe("chineseRuns", () => {
  it("sets the Chinese characters apart from the English words", () => {
    expect(chineseRuns("Chinese (中文)")).toEqual([
      { text: "Chinese (", chinese: false },
      { text: "中文", chinese: true },
      { text: ")", chinese: false },
    ]);
  });

  it("leaves a label with no Chinese as one piece", () => {
    expect(chineseRuns("English")).toEqual([{ text: "English", chinese: false }]);
  });

  it("handles a label that is all Chinese", () => {
    expect(chineseRuns("中文")).toEqual([{ text: "中文", chinese: true }]);
  });
});
