"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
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
    queryKey: keys.detail(id ?? ""),
    queryFn: () => api.getConversation(id as string),
    enabled: Boolean(id),
    staleTime: 30_000,
    refetchOnWindowFocus: false,
    retry: (count, err) => !(err as { status?: number }).status && count < 2,
  });
}
