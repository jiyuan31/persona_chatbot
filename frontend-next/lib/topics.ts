/**
 * "Or talk freely about…" on the new-conversation screen: a Talk freely
 * conversation that opens on a topic. The assistant's greeting asks about it
 * (backend/conversation/greeting.py TOPICS, the same keys and labels), and the
 * conversation is named after it. Nothing is written for the person: they
 * answer in their own words.
 */
export const TOPICS = [
  { key: "family_friends", label: "Family and friends" },
  // Not "Memories from long ago": "Memories" is what the assistant remembers.
  { key: "looking_back", label: "Looking back" },
  // Short enough for a half-width button on a phone.
  { key: "hobbies", label: "Hobbies" },
  { key: "feeling_lonely", label: "Feeling lonely" },
  { key: "missing_someone", label: "Missing someone" },
  { key: "worries", label: "Worries" },
  { key: "aches_pains", label: "Aches and pains" },
] as const;

export type TopicKey = (typeof TOPICS)[number]["key"];

export function topicLabel(key: string | null | undefined): string | null {
  return TOPICS.find((t) => t.key === key)?.label ?? null;
}

const CARED_FOR: Record<string, string> = {
  parent: "my parent",
  spouse_or_partner: "my partner",
  child: "my child",
  other_relative: "my relative",
  friend_or_neighbor: "my friend",
};

/**
 * The caregiver's own topic, first in the row: "Caring for my parent". It
 * starts the conversation that was "Help caring for someone" (focus "care").
 */
export function careTopicLabel(profileValues: Record<string, unknown> | null | undefined): string {
  const who = profileValues?.care_recipient_relationship;
  return `Caring for ${(typeof who === "string" && CARED_FOR[who]) || "someone"}`;
}
