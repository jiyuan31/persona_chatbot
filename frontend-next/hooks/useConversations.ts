"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";

const PAGE_SIZE = 20;

/**
 * ``search`` keeps the conversations whose title or the user's own messages contain it.
 * ``enabled`` false: nothing is fetched (the start screen's Continue card only needs it there).
 */
export function useConversations(status: "active" | "archived" = "active", search = "", enabled = true) {
  return useInfiniteQuery({
    enabled,
    queryKey: keys.list(status, search),
    queryFn: ({ pageParam }) => api.listConversations(pageParam, status, PAGE_SIZE, search),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    // While a new search loads, keep showing the last results instead of a blank list.
    placeholderData: (previous) => previous,
  });
}

export function useConversation(id: string | undefined) {
  return useQuery({
    ...pageQueries.conversation(id ?? ""),
    enabled: Boolean(id),
    refetchOnWindowFocus: false,
  });
}
