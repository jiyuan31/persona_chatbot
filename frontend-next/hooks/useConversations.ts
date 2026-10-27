"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";

const PAGE_SIZE = 20;

export function useConversations(status: "active" | "archived" = "active") {
  return useInfiniteQuery({
    queryKey: keys.list(status),
    queryFn: ({ pageParam }) => api.listConversations(pageParam, status, PAGE_SIZE),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
  });
}

export function useConversation(id: string | undefined) {
  return useQuery({
    ...pageQueries.conversation(id ?? ""),
    enabled: Boolean(id),
    refetchOnWindowFocus: false,
  });
}
