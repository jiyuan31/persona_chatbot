import { describe, expect, it } from "vitest";
import { startQuestion } from "@/components/SessionStart";
import { careTopicLabel, topicLabel, TOPICS } from "@/lib/topics";

describe("start-screen question", () => {
  it("uses the name the person likes to be called, if any", () => {
    expect(startQuestion("Jiyuan")).toBe("What would you like to do, Jiyuan?");
    expect(startQuestion("  ")).toBe("What would you like to do?");
    expect(startQuestion(null)).toBe("What would you like to do?");
  });
});

describe("start-screen topics", () => {
  it("names a conversation after its topic", () => {
    expect(topicLabel("looking_back")).toBe("Looking back");
    expect(topicLabel("weather")).toBeNull();
    expect(topicLabel(null)).toBeNull();
    expect(new Set(TOPICS.map((t) => t.key)).size).toBe(TOPICS.length);
  });

  it("names the caregiver's topic after the person they care for", () => {
    expect(careTopicLabel({ care_recipient_relationship: "parent" })).toBe("Caring for my parent");
    expect(careTopicLabel({ care_recipient_relationship: "spouse_or_partner" })).toBe("Caring for my partner");
    expect(careTopicLabel({ care_recipient_relationship: "prefer_not_to_say" })).toBe("Caring for someone");
    expect(careTopicLabel(undefined)).toBe("Caring for someone");
  });
});
