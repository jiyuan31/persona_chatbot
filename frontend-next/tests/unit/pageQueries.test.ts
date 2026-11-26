import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { pageQueries, prefetchPage, queriesFor } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";

describe("queriesFor", () => {
  it("lists the queries each page loads", () => {
    expect(queriesFor("/chat/memories").map((q) => q.queryKey)).toEqual([keys.memories]);
    expect(queriesFor("/chat/profile").map((q) => q.queryKey)).toEqual([keys.profileSchema, keys.profile]);
    expect(queriesFor("/chat/account").map((q) => q.queryKey)).toEqual([keys.me, keys.authConfig]);
    expect(queriesFor("/chat/abc").map((q) => q.queryKey)).toEqual([keys.detail("abc")]);
  });

  it("treats the Games page as a page, not a conversation called 'games'", () => {
    // The games, and the sticker album for its card.
    expect(queriesFor("/chat/games").map((q) => q.queryKey)).toEqual([["games"], ["game-collection"]]);
  });

  it("loads the sticker album for its own page", () => {
    expect(queriesFor("/chat/games/album").map((q) => q.queryKey)).toEqual([["game-collection"]]);
  });

  it("has nothing to load for pages without data of their own", () => {
    expect(queriesFor("/chat/new")).toEqual([]);
    expect(queriesFor("/chat")).toEqual([]);
    expect(queriesFor("/setup")).toEqual([]);
  });
});

describe("prefetchPage", () => {
  it("fetches once and leaves fresh data alone", async () => {
    const fetch = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(JSON.stringify({ memories: [] }), { status: 200 }));
    const qc = new QueryClient();

    prefetchPage(qc, "/chat/memories");
    await vi.waitFor(() => expect(qc.getQueryData(keys.memories)).toBeDefined());
    prefetchPage(qc, "/chat/memories"); // hovering again

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(String(fetch.mock.calls[0][0])).toBe("/api/users/me/memories");
    // The page reads the same entry, with the same staleTime.
    expect(qc.getQueryState(pageQueries.memories.queryKey)?.status).toBe("success");
    fetch.mockRestore();
  });
});
