import type { MemoryCandidate } from "./types";

export const isCareRecipientMemory = (m: MemoryCandidate) => m.subject === "care_recipient";

/** Memories about the user, and about the person they care for, in their original order. */
export function splitMemoriesBySubject(memories: MemoryCandidate[]) {
  return {
    self: memories.filter((m) => !isCareRecipientMemory(m)),
    careRecipient: memories.filter(isCareRecipientMemory),
  };
}

const CAREGIVER_ROLES = new Set(["caregiver", "both"]);

/** Whether a profile save turned caregiver mode off ("Me and someone I care for" → "Just me"). */
export function stoppedBeingCaregiver(before: unknown, after: unknown): boolean {
  return CAREGIVER_ROLES.has(String(before)) && !CAREGIVER_ROLES.has(String(after));
}

/** The question on a memory offer, naming who it is about. */
export function memoryOfferQuestion(m: MemoryCandidate): string {
  return isCareRecipientMemory(m)
    ? "Would you like me to remember this about the person you care for?"
    : "Would you like me to remember this for future conversations?";
}
