import fs from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import {
  dismissOffer,
  TAG_LABELS,
  cardFacts,
  cardTags,
  groupOfferText,
  groupSection,
  groupTags,
  isForum,
  isOfferDismissed,
  isReddit,
  profileCity,
  siteName,
  splitDescription,
  splitReddit,
  safeWebsite,
  shortArea,
  supportSections,
  telHref,
} from "@/lib/groups";
import { queriesFor } from "@/lib/pageQueries";
import type { BrowseArticle, CommunityGroup } from "@/lib/types";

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

const article = (id: string, section: BrowseArticle["section"]): BrowseArticle => ({
  id,
  title: id,
  publisher: "Example Institute",
  source_url: "https://www.nia.nih.gov/health/" + id,
  section,
  summary: "A short guide.",
});

describe("support and resources", () => {
  const forum: CommunityGroup = { ...calls, id: "forum", formats: ["forum"], topics: ["caregivers"], phone: null };
  const locator: CommunityGroup = { ...calls, id: "locator", section: "practical" };
  const learn = article("wandering", "learn");
  const respite = article("respite", "respite");

  it("puts each group in its section, by format when the server gave none", () => {
    expect(groupSection(calls)).toBe("support");
    expect(groupSection(forum)).toBe("community");
    expect(groupSection(locator)).toBe("practical");
    expect(isForum(forum)).toBe(true);
    expect(isForum(calls)).toBe(false);
  });

  it("sorts groups and articles by what the person needs", () => {
    expect(supportSections([calls, forum, locator, centre], [learn, respite], true)).toEqual({
      nearby: [],
      talk: [calls, centre],
      learn: [learn],
      breakArticles: [respite],
      breakGroups: [locator],
      communities: [forum],
    });
  });

  it("puts local groups in Near you only, not again lower down", () => {
    const localGroup: CommunityGroup = { ...centre, id: "local-group", local: true };
    const localProgram: CommunityGroup = { ...locator, id: "local-program", local: true };
    const sections = supportSections([calls, localGroup, locator, localProgram], [], false);
    expect(sections.nearby).toEqual([localGroup, localProgram]);
    expect(sections.talk).toEqual([calls]);
    expect(sections.breakGroups).toEqual([locator]);
  });

  it("reads the city from the profile", () => {
    expect(profileCity({ location: "  Bethlehem, PA " })).toBe("Bethlehem, PA");
    expect(profileCity({ location: "" })).toBe("");
    expect(profileCity({})).toBe("");
    expect(profileCity(null)).toBe("");
  });

  it("shows the articles to caregivers only, but practical help to everyone", () => {
    const sections = supportSections([calls, locator], [learn, respite], false);
    expect(sections.learn).toEqual([]);
    expect(sections.breakArticles).toEqual([]);
    expect(sections.breakGroups).toEqual([locator]);
  });

  it("keeps the first sentence on the card and the rest for More details", () => {
    expect(
      splitDescription(
        "Groups where family members caring for someone with Alzheimer's meet to talk. A trained person leads each group.",
      ),
    ).toEqual({
      lead: "Groups where family members caring for someone with Alzheimer's meet to talk.",
      rest: "A trained person leads each group.",
    });
    // One sentence: nothing to move.
    expect(splitDescription("A phone line for a friendly chat.")).toEqual({ lead: "A phone line for a friendly chat.", rest: "" });
    // "U.S." does not end the first sentence.
    expect(splitDescription("Groups across the U.S. Meet weekly online. Free.").lead).toBe(
      "Groups across the U.S. Meet weekly online.",
    );
  });

  it("keeps who runs or pays for a group on the card", () => {
    const { lead, rest } = splitDescription(
      "An online forum where caregivers answer each other. Run by AgingCare, a company paid for referrals; the site shows ads.",
    );
    expect(lead).toContain("Run by AgingCare");
    expect(rest).toBe("");
  });

  it("loses no words from any reviewed group description", () => {
    const dir = path.resolve(__dirname, "../../../resources/groups");
    for (const file of fs.readdirSync(dir).filter((f) => f.endsWith(".json"))) {
      const { description } = JSON.parse(fs.readFileSync(path.join(dir, file), "utf-8"));
      const { lead, rest } = splitDescription(description);
      expect(lead.length, file).toBeGreaterThan(0);
      expect(`${lead} ${rest}`.split(/\s+/).filter(Boolean).sort(), file).toEqual(
        description.split(/\s+/).filter(Boolean).sort(),
      );
    }
  });

  it("names the site an article opens", () => {
    expect(siteName("https://www.nia.nih.gov/health/respite")).toBe("nia.nih.gov");
    expect(siteName("not a url")).toBeNull();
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
    // A local group's card names its area like any other; the "Near you" box says it is local.
    expect(cardFacts({ ...calls, local: true, area: "Lehigh County, PA (Lehigh Valley)" })).toEqual([
      "By phone",
      "Free",
      "Lehigh County, PA",
    ]);
    // A note in brackets is left for "More details".
    expect(shortArea("Across the U.S. (groups are local; online groups also offered)")).toBe("Across the U.S.");
    expect(shortArea("Online (Facebook), open to anyone")).toBe("Online (Facebook), open to anyone");
    expect(shortArea("California")).toBe("California");
    expect(groupTags(forum)).toEqual(["forum", "caregivers"]);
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
    // Three-digit helplines (PA 211) dial; other short numbers do not.
    expect(telHref("211")).toBe("tel:211");
    expect(telHref("988")).toBe("tel:988");
    expect(telHref("123")).toBeNull();
    expect(telHref("4567")).toBeNull();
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

  it("prefetches the groups, articles and profile for its link", () => {
    expect(queriesFor("/chat/groups").map((q) => q.queryKey)).toEqual([
      ["community-groups"],
      ["community-articles"],
      ["profile"],
    ]);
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
