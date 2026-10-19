import { describe, expect, it } from "vitest";
import { replyControlsFor } from "@/components/ReplyControls";

const labels = (...args: Parameters<typeof replyControlsFor>) => replyControlsFor(...args).map((c) => c.label);

describe("reply controls", () => {
  it("offers all three when talking freely", () => {
    expect(labels("talk", { pausedOnly: false })).toEqual(["Keep talking", "Give me suggestions", "Pause here"]);
  });

  it("offers no suggestions button when journaling", () => {
    const controls = replyControlsFor("journal", { pausedOnly: false });
    expect(controls.map((c) => c.label)).toEqual(["Keep reflecting", "Pause here"]);
    expect(controls.map((c) => c.interaction)).toEqual(["keep_talking", "pause"]);
  });

  it("only offers to carry on after a pause", () => {
    expect(labels("talk", { pausedOnly: true })).toEqual(["Keep talking"]);
    expect(labels("journal", { pausedOnly: true })).toEqual(["Keep reflecting"]);
  });
});
