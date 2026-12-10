"use client";

import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { setActiveGame } from "@/lib/activeGame";
import { api } from "@/lib/api";
import { writeDraft } from "@/lib/drafts";
import { keys } from "@/lib/queryKeys";
import type { ConversationDetail } from "@/lib/types";

export const isPrivateConversation = (qc: QueryClient, id: string) =>
  qc.getQueryData<ConversationDetail>(keys.detail(id))?.privacy_mode === "ephemeral";

/**
 * End a private session: the server deletes it permanently, and every copy
 * kept in this browser (cache, unsent draft, paused game) is dropped too.
 */
export async function endPrivateSession(qc: QueryClient, id: string) {
  // Drop the cache first so the leave-guard below does not end it twice.
  qc.removeQueries({ queryKey: keys.detail(id) });
  qc.removeQueries({ queryKey: keys.memoryOffers(id) });
  writeDraft(id, "");
  setActiveGame(id, null);
  await api.deleteConversation(id).catch(() => {
    /* already gone, or it expires on its own within the retention window */
  });
}

/**
 * "Keep this conversation": the private session becomes a saved one. The
 * cached copy says so at once, so leaving the page no longer ends it (the
 * guard below reads the cache), and the history list shows it.
 */
export async function keepPrivateSession(qc: QueryClient, id: string) {
  await api.keepConversation(id);
  qc.setQueryData<ConversationDetail>(keys.detail(id), (d) => (d ? { ...d, privacy_mode: "saved" } : d));
  qc.invalidateQueries({ queryKey: keys.lists });
}

/**
 * "Do not save after I leave": moving from a private conversation to any
 * other page in the app ends it. Closing the window cannot be detected
 * reliably; the server deletes it after the stated retention period instead.
 */
export function useEndPrivateSessionOnLeave() {
  const qc = useQueryClient();
  const pathname = usePathname();
  const previous = useRef(pathname);

  useEffect(() => {
    const before = previous.current;
    previous.current = pathname;
    const match = /^\/chat\/([^/]+)$/.exec(before);
    if (!match || before === pathname) return;
    const id = decodeURIComponent(match[1]);
    if (isPrivateConversation(qc, id)) void endPrivateSession(qc, id);
  }, [pathname, qc]);
}

/** Hours a private session is kept after its last message (from the backend). */
export function usePrivateRetentionHours(): number | null {
  const config = useQuery({ queryKey: keys.authConfig, queryFn: api.authConfig, staleTime: Infinity });
  return config.data?.private_session_retention_hours ?? null;
}
