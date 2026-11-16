import { describe, expect, it } from "vitest";
import { isAdviceReply, replyControlsFor } from "@/components/ReplyControls";

const labels = (...args: Parameters<typeof replyControlsFor>) => replyControlsFor(...args).map((c) => c.label);

describe("reply controls", () => {
  it("offers all three when talking freely", () => {
    expect(labels("talk", { pausedOnly: false })).toEqual(["Keep talking", "Give advice", "Pause here"]);
  });

  it("offers no suggestions button when journaling", () => {
    const controls = replyControlsFor("journal", { pausedOnly: false });
    expect(controls.map((c) => c.label)).toEqual(["Keep reflecting", "Pause here"]);
    expect(controls.map((c) => c.interaction)).toEqual(["keep_talking", "pause"]);
  });

  it("asks for more, not advice, in an information conversation", () => {
    const controls = replyControlsFor("information", { pausedOnly: false });
    expect(controls.map((c) => c.label)).toEqual(["Tell me more", "Pause here"]);
    expect(controls.map((c) => c.interaction)).toEqual(["keep_talking", "pause"]);
  });

  it("works towards a step when planning", () => {
    const controls = replyControlsFor("plan", { pausedOnly: false });
    expect(controls.map((c) => c.label)).toEqual(["Keep planning", "Suggest a step", "Pause here"]);
    expect(controls.map((c) => c.interaction)).toEqual(["keep_talking", "suggestions", "pause"]);
    // After a suggested step, it is not offered again straight away.
    expect(labels("plan", { pausedOnly: false, adviceGiven: true })).toEqual(["Keep planning", "Pause here"]);
  });

  it("does not offer advice again right after advice", () => {
    expect(labels("talk", { pausedOnly: false, adviceGiven: true })).toEqual(["Keep talking", "Pause here"]);
    expect(isAdviceReply({ gmmar_stage: "recommend" })).toBe(true);
    expect(isAdviceReply({ interaction: "suggestions" })).toBe(true);
    expect(isAdviceReply({ gmmar_stage: "ask" })).toBe(false);
    expect(isAdviceReply(undefined)).toBe(false);
  });

  it("only offers to carry on after a pause", () => {
    expect(labels("talk", { pausedOnly: true })).toEqual(["Keep talking"]);
    expect(labels("journal", { pausedOnly: true })).toEqual(["Keep reflecting"]);
    expect(labels("information", { pausedOnly: true })).toEqual(["Tell me more"]);
    expect(labels("plan", { pausedOnly: true })).toEqual(["Keep planning"]);
  });

  it("keeps only the way out when mood chips answer a caregiver check-in", () => {
    expect(labels("talk", { pausedOnly: false, answeringCheckIn: true })).toEqual(["Pause here"]);
  });
});
