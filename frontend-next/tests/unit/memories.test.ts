import { describe, expect, it } from "vitest";
import { memoryOfferQuestion, splitMemoriesBySubject, stoppedBeingCaregiver } from "@/lib/memories";
import type { MemoryCandidate } from "@/lib/types";

const memory = (id: string, subject?: MemoryCandidate["subject"]): MemoryCandidate => ({
  id,
  memory_type: "routine",
  value: `memory ${id}`,
  ...(subject ? { subject } : {}),
});

describe("caregiver memories", () => {
  it("splits memories by who they are about, keeping order", () => {
    const groups = splitMemoriesBySubject([
      memory("1", "self"),
      memory("2", "care_recipient"),
      memory("3"),
      memory("4", "care_recipient"),
    ]);
    expect(groups.self.map((m) => m.id)).toEqual(["1", "3"]);
    expect(groups.careRecipient.map((m) => m.id)).toEqual(["2", "4"]);
  });

  it("treats a memory without a subject as about the user", () => {
    expect(splitMemoriesBySubject([memory("1")]).careRecipient).toEqual([]);
  });

  it("notices when caregiver mode is switched off", () => {
    expect(stoppedBeingCaregiver("caregiver", "self")).toBe(true);
    expect(stoppedBeingCaregiver("both", "self")).toBe(true);
    expect(stoppedBeingCaregiver("caregiver", "both")).toBe(false);
    expect(stoppedBeingCaregiver("self", "self")).toBe(false);
    expect(stoppedBeingCaregiver(undefined, "self")).toBe(false);
  });

  it("names the care recipient in the offer question", () => {
    expect(memoryOfferQuestion(memory("1", "care_recipient"))).toMatch(/person you care for/);
    expect(memoryOfferQuestion(memory("2"))).toBe("Would you like me to remember this for future conversations?");
  });
});
