import { beforeEach, describe, expect, it } from "vitest";
import {
  dismissOffer,
  filterGroups,
  FILTER_OPTIONS,
  TAG_LABELS,
  cardFacts,
  cardTags,
  groupOfferText,
  groupTags,
  isForum,
  isOfferDismissed,
  isReddit,
  splitReddit,
  safeWebsite,
  shortArea,
  splitForums,
  telHref,
} from "@/lib/groups";
import { queriesFor } from "@/lib/pageQueries";
import type { CommunityGroup } from "@/lib/types";

const calls: CommunityGroup = {
  id: "friendly-calls",
  name: "Friendly Calls",
  organization: "Example Org",
  description: "A volunteer calls you each week.",
  formats: ["phone"],
  topics: ["friendship"],
  cost: "free",
  how_to_join: "Call the number.",
  phone: "888.670.1360",
  website: "https://example.org/calls",
  area: "Anywhere in the U.S.",
};
const centre: CommunityGroup = { ...calls, id: "centre", formats: ["in_person", "online"], phone: null };

describe("find a group", () => {
  it("filters by how people meet", () => {
    expect(filterGroups([calls, centre], "all")).toEqual([calls, centre]);
    expect(filterGroups([calls, centre], "phone")).toEqual([calls]);
    expect(filterGroups([calls, centre], "online")).toEqual([centre]);
    expect(filterGroups([calls, centre], "in_person")).toEqual([centre]);
  });

  it("shows member-run forums apart, and groups for caregivers on their own", () => {
    const forum: CommunityGroup = { ...calls, id: "forum", formats: ["forum"], topics: ["caregivers"], phone: null };
    expect(filterGroups([calls, centre, forum], "forum")).toEqual([forum]);
    expect(filterGroups([calls, centre, forum], "caregivers")).toEqual([forum]);
    // A forum is not a group that meets online.
    expect(filterGroups([calls, centre, forum], "online")).toEqual([centre]);
    expect(splitForums([forum, calls, centre])).toEqual({ led: [calls, centre], forums: [forum] });
    expect(isForum(forum)).toBe(true);
    expect(isForum(calls)).toBe(false);
  });

  it("tags each card with how people meet, then For caregivers", () => {
    expect(groupTags(calls)).toEqual(["phone"]);
    // Always the same order, whatever order the data lists them in.
    expect(groupTags({ ...centre, formats: ["online", "in_person"], topics: ["caregivers", "grief"] })).toEqual([
      "in_person",
      "online",
      "caregivers",
    ]);
    expect(TAG_LABELS.caregivers).toBe("For caregivers");
  });

  it("leaves Message board off the card, since its section says so", () => {
    const forum: CommunityGroup = { ...calls, formats: ["forum"], topics: ["caregivers"] };
    expect(cardTags(forum)).toEqual(["caregivers"]);
    // The one line of facts on a short card: how, cost, where.
    expect(cardFacts({ ...calls, area: "California" })).toEqual(["By phone", "Free", "California"]);
    expect(cardFacts(forum)).toEqual(["For caregivers", "Free", "Anywhere in the U.S."]);
    // A note in brackets is left for "More details".
    expect(shortArea("Across the U.S. (groups are local; online groups also offered)")).toBe("Across the U.S.");
    expect(shortArea("Online (Facebook), open to anyone")).toBe("Online (Facebook), open to anyone");
    expect(shortArea("California")).toBe("California");
    // Still filterable.
    expect(groupTags(forum)).toEqual(["forum", "caregivers"]);
  });

  it("offers one Show list: everything, each section, then every tag", () => {
    expect(FILTER_OPTIONS.slice(0, 3).map((o) => o.label)).toEqual([
      "Everything",
      "Groups and phone lines",
      "Message boards",
    ]);
    const values = FILTER_OPTIONS.map((o) => o.value);
    expect([...values.filter((v) => v !== "all" && v !== "led")].sort()).toEqual(Object.keys(TAG_LABELS).sort());
  });

  it("shows either section on its own", () => {
    const forum: CommunityGroup = { ...calls, id: "forum", formats: ["forum"] };
    expect(filterGroups([calls, forum, centre], "led")).toEqual([calls, centre]);
    expect(filterGroups([calls, forum, centre], "forum")).toEqual([forum]);
  });

  it("lists Reddit communities together, by their web address", () => {
    const board: CommunityGroup = { ...calls, id: "board", formats: ["forum"], website: "https://www.alzconnected.org/" };
    const sub: CommunityGroup = { ...board, id: "sub", website: "https://www.reddit.com/r/dementia/" };
    const old: CommunityGroup = { ...board, id: "old", website: "https://old.reddit.com/r/AgingParents/" };
    expect(splitReddit([sub, board, old])).toEqual({ boards: [board], reddit: [sub, old] });
    // Only reddit.com itself, not a look-alike address.
    expect(isReddit({ ...board, website: "https://notreddit.com/r/x" })).toBe(false);
    expect(isReddit({ ...board, website: "not a url" })).toBe(false);
  });

  it("makes a phone link from a number however it is written", () => {
    expect(telHref("888.670.1360")).toBe("tel:8886701360");
    expect(telHref("(877) 797-7299")).toBe("tel:8777977299");
    expect(telHref("1800 375 8600")).toBe("tel:18003758600");
    expect(telHref("+65 6259 0802")).toBe("tel:+6562590802");
    expect(telHref(null)).toBeNull();
    expect(telHref("call us")).toBeNull();
  });

  it("only links to web pages", () => {
    expect(safeWebsite("https://example.org/calls")).toBe("https://example.org/calls");
    expect(safeWebsite("javascript:alert(1)")).toBeNull();
    expect(safeWebsite("not a url")).toBeNull();
  });

  it("words the offer by why it was made", () => {
    expect(groupOfferText("lonely")).toMatch(/^Some people find it helps/);
    expect(groupOfferText("lonely")).toContain("Would you like");
    expect(groupOfferText("asked")).not.toContain("lonely");
  });

  it("prefetches the groups for its link", () => {
    expect(queriesFor("/chat/groups").map((q) => q.queryKey)).toEqual([["community-groups"]]);
  });
});

describe("Not now", () => {
  beforeEach(() => localStorage.clear());

  it("is remembered per reply on this device", () => {
    expect(isOfferDismissed("m1")).toBe(false);
    dismissOffer("m1");
    dismissOffer("m1");
    expect(isOfferDismissed("m1")).toBe(true);
    expect(isOfferDismissed("m2")).toBe(false);
    expect(JSON.parse(localStorage.getItem("pb-group-offer-dismissed") ?? "[]")).toEqual(["m1"]);
  });

  it("keeps only the latest few", () => {
    for (let i = 0; i < 60; i++) dismissOffer(`m${i}`);
    expect(isOfferDismissed("m0")).toBe(false);
    expect(isOfferDismissed("m59")).toBe(true);
  });
});
