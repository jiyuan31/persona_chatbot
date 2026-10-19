import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { keys } from "@/lib/queryKeys";
import { formatWhen, parseUtc } from "@/lib/dates";
import { mediaUrl } from "@/lib/media";
import { moveDraft, readDraft, writeDraft } from "@/lib/drafts";
import type { ConversationDetail } from "@/lib/types";

describe("mediaUrl", () => {
  it("keeps relative media paths", () => {
    expect(mediaUrl("/media/activities/a.png")).toBe("/media/activities/a.png");
  });
  it("reduces absolute backend URLs to same-origin paths", () => {
    expect(mediaUrl("http://localhost:8000/media/avatars/x.png")).toBe("/media/avatars/x.png");
  });
  it("returns null for empty or invalid input", () => {
    expect(mediaUrl(null)).toBeNull();
    expect(mediaUrl("not a url")).toBeNull();
  });
});

describe("formatWhen", () => {
  const now = new Date(2026, 9, 18, 12, 0);
  it("formats today, yesterday and older dates", () => {
    expect(formatWhen(new Date(2026, 9, 18, 10, 30).toISOString(), now)).toMatch(/^Today, /);
    expect(formatWhen(new Date(2026, 9, 17, 23, 0).toISOString(), now)).toBe("Yesterday");
    expect(formatWhen(new Date(2026, 9, 3, 9, 0).toISOString(), now)).toMatch(/3/);
  });
  it("tolerates missing values", () => {
    expect(formatWhen(null)).toBe("");
  });
});

describe("parseUtc", () => {
  it("reads offset-less backend timestamps as UTC", () => {
    expect(parseUtc("2026-10-19T00:52:44.612806").toISOString()).toBe("2026-10-19T00:52:44.612Z");
  });
  it("keeps explicit offsets", () => {
    expect(parseUtc("2026-10-19T00:52:44Z").toISOString()).toBe("2026-10-19T00:52:44.000Z");
    expect(parseUtc("2026-10-18T20:52:44-04:00").toISOString()).toBe("2026-10-19T00:52:44.000Z");
  });
});

describe("drafts", () => {
  it("keeps one draft per conversation", () => {
    writeDraft("a", "hello");
    writeDraft("b", "world");
    expect(readDraft("a")).toBe("hello");
    expect(readDraft("b")).toBe("world");
    moveDraft("a", "c");
    expect(readDraft("a")).toBe("");
    expect(readDraft("c")).toBe("hello");
  });
});

describe("cache keying", () => {
  // The send mutation writes to keys.detail(originId) so a reply can never
  // land in a conversation the user has since switched to.
  it("isolates conversations", () => {
    const qc = new QueryClient();
    const base = { messages: [] } as unknown as ConversationDetail;
    qc.setQueryData(keys.detail("A"), { ...base, id: "A" });
    qc.setQueryData(keys.detail("B"), { ...base, id: "B" });
    qc.setQueryData<ConversationDetail>(keys.detail("A"), (d) => d && { ...d, title: "reply landed in A" });
    expect(qc.getQueryData<ConversationDetail>(keys.detail("A"))?.title).toBe("reply landed in A");
    expect(qc.getQueryData<ConversationDetail>(keys.detail("B"))?.title).toBeUndefined();
  });
  it("list keys share the invalidation prefix", () => {
    expect(keys.list("active")[0]).toBe(keys.lists[0]);
    expect(keys.detail("A")[0]).not.toBe(keys.lists[0]);
  });
});
