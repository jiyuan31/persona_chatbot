import type { BrowseArticle, CommunityGroup, GroupFormat, GroupOfferKind } from "./types";

/** A tag on a group card: how people meet, or "caregivers" (for people caring for someone). */
export type GroupTag = GroupFormat | "caregivers";

/** The page's name: it holds more than groups (the route stays /chat/groups). */
export const SUPPORT_PAGE_TITLE = "Support and resources";

/** A section of Support and resources, by what the person needs (CareMirror, Fig. 2d). */
export type SupportSectionId = "talk" | "learn" | "break" | "communities";

/** Opens About you at the city question (app/chat/profile/page.tsx). */
export const LOCATION_SETTING_HASH = "#location";

/** The city or region the user typed on About you, or "". */
export function profileCity(values: Record<string, unknown> | null | undefined): string {
  const city = values?.location;
  return typeof city === "string" ? city.trim() : "";
}

export type SupportSections = {
  /** Groups for the user's own area (backend/community/local.py), shown first and open. */
  nearby: CommunityGroup[];
  /** Groups and phone lines: people to talk with. */
  talk: CommunityGroup[];
  /** Articles to read (caregivers only). */
  learn: BrowseArticle[];
  /** A break and practical help: respite articles (caregivers only) and practical services. */
  breakArticles: BrowseArticle[];
  breakGroups: CommunityGroup[];
  /** Member-run message boards. */
  communities: CommunityGroup[];
};

/** Where a group goes: the server's section, or by format for an older response. */
export function groupSection(group: CommunityGroup): NonNullable<CommunityGroup["section"]> {
  return group.section ?? (isForum(group) ? "community" : "support");
}

/** Sorts groups and articles into the page's sections. Articles are for caregivers, so others get none. */
export function supportSections(
  groups: CommunityGroup[],
  articles: BrowseArticle[],
  caregiver: boolean,
): SupportSections {
  const shownArticles = caregiver ? articles : [];
  // Local groups go only in "Near you", so they are not repeated lower down.
  const countryWide = groups.filter((g) => !g.local);
  return {
    nearby: groups.filter((g) => g.local),
    talk: countryWide.filter((g) => groupSection(g) === "support"),
    learn: shownArticles.filter((a) => a.section === "learn"),
    breakArticles: shownArticles.filter((a) => a.section === "respite"),
    breakGroups: countryWide.filter((g) => groupSection(g) === "practical"),
    communities: countryWide.filter((g) => groupSection(g) === "community"),
  };
}

/** How many items a section shows before "Show N more". */
export const SHORT_LIST = 3;

/** The site an article link opens, for its button ("Read on nia.nih.gov"). */
export function siteName(url: string): string | null {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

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
  return [
    ...cardTags(group).map((tag) => TAG_LABELS[tag]),
    COST_LABELS[group.cost] ?? group.cost,
    shortArea(group.area),
  ];
}

/** The area without a note in brackets ("Across the U.S. (groups are local; …)" → "Across the U.S."),
 * so the facts line stays short; the whole text is under "More details". */
export function shortArea(area: string): string {
  return area.replace(/\s*\([^)]*\)\s*$/, "").trim() || area;
}

/**
 * A group's description, split for a short card: the first sentence on the card, the rest under
 * "More details", so nothing reviewed is lost. A sentence about who runs or pays for it ("Run by …")
 * stays on the card: people should see that before they join. "U.S." and similar do not end a sentence.
 */
export function splitDescription(text: string): { lead: string; rest: string } {
  const sentences: string[] = [];
  let start = 0;
  const end = /[.!?]\s+(?=[A-Z"“])/g;
  for (let m = end.exec(text); m; m = end.exec(text)) {
    const upto = text.slice(start, m.index + 1);
    // An abbreviation such as "U.S." or "e.g." is not the end of a sentence.
    if (/\b(?:[A-Za-z]\.){2,}$|\be\.g\.$|\bi\.e\.$/.test(upto)) continue;
    sentences.push(upto.trim());
    start = m.index + m[0].length;
  }
  sentences.push(text.slice(start).trim());
  const lead = sentences.filter((s, i) => i === 0 || /^Run by\b/.test(s));
  const rest = sentences.filter((s, i) => i > 0 && !/^Run by\b/.test(s));
  return { lead: lead.join(" "), rest: rest.join(" ") };
}

export function isForum(group: CommunityGroup): boolean {
  return group.formats.includes("forum");
}

export const COST_LABELS: Record<CommunityGroup["cost"], string> = {
  free: "Free",
  low_cost: "Low cost",
  varies: "Cost varies",
};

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
  // Three-digit helplines such as 211 and 988 dial as they are; other short
  // numbers are more likely a typo than a real line.
  if (/^[2-9]11$|^988$/.test(digits)) return `tel:${digits}`;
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
