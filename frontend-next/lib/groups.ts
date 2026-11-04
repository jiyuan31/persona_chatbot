import type { CommunityGroup, GroupFormat, GroupOfferKind } from "./types";

/** A tag on a group card: how people meet, or "caregivers" (for people caring for someone). */
export type GroupTag = GroupFormat | "caregivers";
/** What the page shows: every group, one of its two sections ("led": groups and
 * phone lines; "forum": message boards), or those with one tag (the "Show" list). */
export type GroupFilter = GroupTag | "all" | "led";

/** The "Show" list, in order: everything, each section, then each tag. */
export const FILTER_OPTIONS: { value: GroupFilter; label: string }[] = [
  // Not "All groups": that read as "all of Groups and phone lines", not the whole page.
  { value: "all", label: "Everything" },
  { value: "led", label: "Groups and phone lines" },
  { value: "forum", label: "Message boards" },
  { value: "in_person", label: "In person" },
  { value: "phone", label: "By phone" },
  // "Online meetings" (at set times, by video) vs "Message boards" (post any time):
  // "Online" and "Online forums" side by side were easy to confuse.
  { value: "online", label: "Online meetings" },
  { value: "caregivers", label: "For caregivers" },
];

export const TAG_LABELS: Record<GroupTag, string> = {
  in_person: "In person",
  phone: "By phone",
  online: "Online meetings",
  forum: "Message board",
  caregivers: "For caregivers",
};

/** The tags a card shows, in the same order on every card. */
export function groupTags(group: CommunityGroup): GroupTag[] {
  const tags: GroupTag[] = (["in_person", "phone", "online", "forum"] as const).filter((f) =>
    group.formats.includes(f),
  );
  if (group.topics.includes("caregivers")) tags.push("caregivers");
  return tags;
}

/** The tags shown on a card: not "Message board", which the section heading above it already says. */
export function cardTags(group: CommunityGroup): GroupTag[] {
  return groupTags(group).filter((tag) => tag !== "forum");
}

/** The one line of facts on a card, e.g. "By phone · Free · California": how, cost and where. */
export function cardFacts(group: CommunityGroup): string[] {
  return [...cardTags(group).map((tag) => TAG_LABELS[tag]), COST_LABELS[group.cost] ?? group.cost, shortArea(group.area)];
}

/** The area without a note in brackets ("Across the U.S. (groups are local; …)" → "Across the U.S."),
 * so the facts line stays short; the whole text is under "More details". */
export function shortArea(area: string): string {
  return area.replace(/\s*\([^)]*\)\s*$/, "").trim() || area;
}

/** Shown once above the message boards: there, strangers can message the user. The advice is in "Staying safe". */
export const FORUM_NOTE =
  "Posts come from other members, not from staff, and other members may message you.";

export function isForum(group: CommunityGroup): boolean {
  return group.formats.includes("forum");
}

export const COST_LABELS: Record<CommunityGroup["cost"], string> = {
  free: "Free",
  low_cost: "Low cost",
  varies: "Cost varies",
};

export function filterGroups(groups: CommunityGroup[], filter: GroupFilter): CommunityGroup[] {
  if (filter === "all") return groups;
  if (filter === "led") return groups.filter((g) => !isForum(g));
  return groups.filter((g) => groupTags(g).includes(filter));
}

/** Groups led by an organization first, then member-run forums, each in a section of its own. */
export function splitForums(groups: CommunityGroup[]): { led: CommunityGroup[]; forums: CommunityGroup[] } {
  return { led: groups.filter((g) => !isForum(g)), forums: groups.filter(isForum) };
}

/** A community on reddit.com: they all work the same way, so they are listed together under one note. */
export function isReddit(group: CommunityGroup): boolean {
  try {
    const host = new URL(group.website).hostname.toLowerCase();
    return host === "reddit.com" || host.endsWith(".reddit.com");
  } catch {
    return false;
  }
}

/** Message boards, with the Reddit communities apart (shown after the others). */
export function splitReddit(forums: CommunityGroup[]): { boards: CommunityGroup[]; reddit: CommunityGroup[] } {
  return { boards: forums.filter((g) => !isReddit(g)), reddit: forums.filter(isReddit) };
}

/** Said once above the Reddit communities instead of on every card. */
export const REDDIT_NOTE =
  "Reddit is a public website, and each community is run by volunteer moderators. You can read without an account; to post, make a free account with a name that isn't your real one. Anyone can read what you post, and other users can message you.";

/** A `tel:` link for a number as the organization writes it ("888.670.1360", "1800 375 8600"). */
export function telHref(phone: string | null | undefined): string | null {
  if (!phone) return null;
  const digits = phone.replace(/[^\d+]/g, "").replace(/(?!^)\+/g, "");
  return digits.replace("+", "").length >= 6 ? `tel:${digits}` : null;
}

/** Only http(s) links are shown; anything else in the data is dropped. */
export function safeWebsite(url: string): string | null {
  try {
    const { protocol } = new URL(url);
    return protocol === "https:" || protocol === "http:" ? url : null;
  } catch {
    return null;
  }
}

/** The line on the card under a reply (backend/community/offer.py). */
export function groupOfferText(kind: GroupOfferKind): string {
  return kind === "asked"
    ? "There are some groups you could look at, in person, by phone or online."
    : "Some people find it helps to talk with others. Would you like to see some groups, in person, by phone or online?";
}

const DISMISSED_KEY = "pb-group-offer-dismissed";

/** "Not now" on an offer is remembered on this device only. */
export function isOfferDismissed(messageId: string): boolean {
  try {
    return (JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? "[]") as string[]).includes(messageId);
  } catch {
    return false;
  }
}

export function dismissOffer(messageId: string): void {
  try {
    const ids = JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? "[]") as string[];
    // Only the latest few are kept: older replies have scrolled away.
    localStorage.setItem(DISMISSED_KEY, JSON.stringify([...ids.filter((id) => id !== messageId), messageId].slice(-50)));
  } catch {
    // Storage blocked: the offer just comes back after a reload.
  }
}
