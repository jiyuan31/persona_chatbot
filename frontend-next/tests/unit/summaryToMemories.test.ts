import { describe, expect, it } from "vitest";
import { MEMORIES_HREF, SUMMARIES_HREF } from "@/components/HistoryTabs";
import { keptUntil } from "@/components/SummaryToMemories";

describe("Remember from this summary", () => {
  it("says until when a plan is kept, counting from today", () => {
    const tuesday = new Date(2026, 11, 8, 15, 0);
    // In the app's date style, as on Your mood's calendar ("Tue 8 Dec").
    expect(keptUntil(4, tuesday)).toBe("kept until Sat 12 Dec");
    expect(keptUntil(30, tuesday)).toBe("kept until Thu 7 Jan");
  });

  it("keeps Memories and History › Summaries at their old addresses", () => {
    expect(MEMORIES_HREF).toBe("/chat/memories");
    expect(SUMMARIES_HREF).toBe("/chat/summaries");
  });
});
