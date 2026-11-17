import { describe, expect, it } from "vitest";
import { groupFollowUps } from "@/components/ProfileFields";
import type { ProfileField } from "@/lib/types";

const field = (key: string, showIf?: string): ProfileField =>
  ({
    key,
    field_type: "single_choice",
    question: key,
    options: [],
    show_if: showIf ? { field: showIf, values: ["caregiver", "both"] } : null,
  }) as unknown as ProfileField;

describe("groupFollowUps", () => {
  it("puts the questions an answer reveals with that question", () => {
    const groups = groupFollowUps([
      field("support_goal"),
      field("caregiver_role"),
      field("care_recipient_relationship", "caregiver_role"),
      field("care_recipient_conditions", "caregiver_role"),
      field("care_recipient_living", "caregiver_role"),
      field("country"),
    ]);
    expect(groups.map((g) => [g.field.key, g.followUps.map((f) => f.key)])).toEqual([
      ["support_goal", []],
      ["caregiver_role", ["care_recipient_relationship", "care_recipient_conditions", "care_recipient_living"]],
      ["country", []],
    ]);
  });

  it("leaves every question on its own when nothing is revealed", () => {
    const groups = groupFollowUps([field("caregiver_role"), field("country")]);
    expect(groups.every((g) => g.followUps.length === 0)).toBe(true);
  });
});
