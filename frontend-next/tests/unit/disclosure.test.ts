import { describe, expect, it } from "vitest";
import { detectDisclosures, suggestRedaction, type DisclosureKind } from "@/lib/disclosure";

const kinds = (text: string): DisclosureKind[] => detectDisclosures(text).map((f) => f.kind);
const suggest = (text: string) => suggestRedaction(text, detectDisclosures(text));

describe("detectDisclosures: identifying details", () => {
  it("handles the example from the requirements", () => {
    const text = "My mother, Jane Smith, lives at 12 Example Road.";
    expect(kinds(text)).toEqual(["name", "address"]);
    expect(suggest(text)).toBe("My mother lives nearby.");
  });

  it.each([
    ["Call me on (555) 123-4567 tomorrow.", "phone", "Call me on [phone number] tomorrow."],
    ["My number is 555.123.4567", "phone", "My number is [phone number]"],
    ["Email me at jane.smith@example.com please", "email", "Email me at [email address] please"],
    ["My SSN is 123-45-6789", "government_id", "My SSN is [ID number]"],
    ["Her Medicare number is 1EG4-TE5-MK73.", "government_id", "Her Medicare number is [ID number]."],
    ["The MRN is 00123456", "medical_record", "The MRN is [record number]"],
    ["Send it to PO Box 42", "address", "Send it to [address]"],
    ["We met at 5 Oak St, Apt 3 last week", "address", "We met at [address] last week"],
    ["I had lunch with Robert Johnson today.", "name", "I had lunch with [name] today."],
    ["Her name is Kim Lee.", "name", "Her name is [name]."],
    ["My friend Mary Brown called.", "name", "My friend called."],
    ["I saw Dr. Alan Patel yesterday.", "name", "I saw the doctor yesterday."],
  ])("%s", (text, kind, suggested) => {
    expect(kinds(text)).toContain(kind);
    expect(suggest(text)).toBe(suggested);
  });

  it("flags detailed health information about someone else and trims the specifics", () => {
    const text = "My husband takes 10 mg of donepezil for Alzheimer's.";
    expect(kinds(text)).toEqual(["clinical_detail"]);
    expect(suggest(text)).toBe("My husband takes donepezil for Alzheimer's.");

    const labs = "My mother has diabetes and her A1C is 9.2 now.";
    expect(kinds(labs)).toEqual(["clinical_detail"]);
    expect(suggest(labs)).toBe("My mother has diabetes and her A1C is [result] now.");
  });

  it("flags health details tied to a full name", () => {
    expect(kinds("Linda Carter was diagnosed with cancer.")).toEqual(["name", "clinical_detail"]);
  });
});

describe("detectDisclosures: ordinary talk is not flagged", () => {
  it.each([
    "My mother is visiting this weekend.",
    "My husband and I went for a walk.",
    "My mother has dementia and I worry about her.",
    "My father was diagnosed with diabetes last year.",
    "I walked 5000 steps and drank 8 glasses of water.",
    "My appointment is at 3:30 on 10/19/2026.",
    "It cost $1,200 in 1955.",
    "We had a picnic in Central Park in New York City.",
    "Merry Christmas! Happy New Year to you.",
    "I take my blood pressure medicine every morning.",
    "I walked 2 miles down the road.",
    "Thank you Mei, that helps.",
  ])("%s", (text) => {
    expect(detectDisclosures(text)).toEqual([]);
  });
});

describe("suggestRedaction", () => {
  it("leaves the message unchanged when nothing can be changed automatically", () => {
    const text = "My sister had a biopsy and has stage 2 cancer.";
    expect(kinds(text)).toEqual(["clinical_detail"]);
    expect(suggest(text)).toBe(text);
  });

  it("handles several findings at once", () => {
    expect(suggest("Ask Susan Miller at 555-123-4567 or susan@example.org.")).toBe(
      "Ask [name] at [phone number] or [email address].",
    );
  });
});
