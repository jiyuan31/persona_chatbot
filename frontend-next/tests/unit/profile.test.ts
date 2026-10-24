import { describe, expect, it } from "vitest";
import {
  checkProfileValues,
  initialProfileValues,
  isProfileFieldShown,
  profileValuesToSave,
  toggleChoice,
  visibleProfileFields,
} from "@/lib/profile";
import type { ProfileField } from "@/lib/types";

const field = (over: Partial<ProfileField>): ProfileField => ({
  key: "f",
  field_type: "single_choice",
  default: "",
  question: "?",
  instruction: null,
  required: false,
  sensitive: false,
  include_in_onboarding: true,
  options: [],
  max_length: null,
  maximum_selections: null,
  show_if: null,
  ...over,
});

const opts = (...values: string[]) => values.map((value) => ({ value, label: value, prompt_value: null }));
const caregiverOnly = { field: "caregiver_role", values: ["caregiver", "both"] };

const fields: ProfileField[] = [
  field({ key: "preferred_name", field_type: "text", max_length: 5 }),
  field({ key: "caregiver_role", default: "self", options: opts("self", "caregiver", "both") }),
  field({
    key: "care_recipient_relationship",
    default: "prefer_not_to_say",
    options: opts("parent", "prefer_not_to_say"),
    show_if: caregiverOnly,
  }),
  field({
    key: "care_recipient_conditions",
    field_type: "multiple_choice",
    default: [],
    options: opts("mobility", "daily_tasks", "other"),
    maximum_selections: 2,
    show_if: caregiverOnly,
  }),
  field({ key: "location", field_type: "text", default: "", max_length: 60 }),
];

const keysOf = (fs: ProfileField[]) => fs.map((f) => f.key);

describe("show_if", () => {
  it("shows a field with no show_if", () => {
    expect(isProfileFieldShown(fields[0], {})).toBe(true);
  });

  it.each([
    ["self", false],
    ["caregiver", true],
    ["both", true],
  ])("caregiver_role=%s → care-recipient questions shown: %s", (role, shown) => {
    expect(isProfileFieldShown(fields[2], { caregiver_role: role })).toBe(shown);
  });

  it("hides the field when the controlling value is missing or not a string", () => {
    expect(isProfileFieldShown(fields[2], {})).toBe(false);
    expect(isProfileFieldShown(fields[2], { caregiver_role: ["caregiver"] })).toBe(false);
  });

  it("keeps schema order for the visible fields", () => {
    expect(keysOf(visibleProfileFields(fields, { caregiver_role: "self" }))).toEqual([
      "preferred_name",
      "caregiver_role",
      "location",
    ]);
    expect(keysOf(visibleProfileFields(fields, { caregiver_role: "both" }))).toEqual(keysOf(fields));
  });
});

describe("profileValuesToSave", () => {
  it("resets hidden answers to their default and trims text", () => {
    const saved = profileValuesToSave(fields, {
      preferred_name: "  Ann ",
      caregiver_role: "self",
      care_recipient_relationship: "parent",
      care_recipient_conditions: ["mobility"],
      location: " Bethlehem, PA ",
    });
    expect(saved).toEqual({
      preferred_name: "Ann",
      caregiver_role: "self",
      care_recipient_relationship: "prefer_not_to_say",
      care_recipient_conditions: [],
      location: "Bethlehem, PA",
    });
  });

  it("keeps care-recipient answers for caregivers", () => {
    const saved = profileValuesToSave(fields, {
      caregiver_role: "caregiver",
      care_recipient_relationship: "parent",
      care_recipient_conditions: ["mobility"],
    });
    expect(saved.care_recipient_relationship).toBe("parent");
    expect(saved.care_recipient_conditions).toEqual(["mobility"]);
    expect(saved.location).toBe("");
  });
});

describe("checkProfileValues", () => {
  it("flags too-long text and too many choices", () => {
    expect(
      checkProfileValues(fields, {
        preferred_name: "Alexandra",
        caregiver_role: "both",
        care_recipient_conditions: ["mobility", "daily_tasks", "other"],
      }),
    ).toEqual({
      preferred_name: "Please use no more than 5 characters.",
      care_recipient_conditions: "Please choose no more than 2 options.",
    });
  });

  it("ignores hidden fields", () => {
    expect(
      checkProfileValues(fields, { caregiver_role: "self", care_recipient_conditions: ["a", "b", "c"] }),
    ).toEqual({});
  });
});

describe("helpers", () => {
  it("toggles choices in schema order", () => {
    const f = fields[3];
    expect(toggleChoice(f, ["other"], "mobility")).toEqual(["mobility", "other"]);
    expect(toggleChoice(f, ["mobility", "other"], "mobility")).toEqual(["other"]);
    expect(toggleChoice(f, undefined, "other")).toEqual(["other"]);
  });

  it("layers saved answers over defaults", () => {
    const schema = { title: "", introduction: "", fields, defaults: { caregiver_role: "self", location: "" } };
    expect(initialProfileValues(schema, { caregiver_role: "both" })).toEqual({ caregiver_role: "both", location: "" });
    expect(initialProfileValues(schema, undefined)).toEqual(schema.defaults);
  });
});
