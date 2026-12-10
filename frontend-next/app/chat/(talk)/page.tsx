"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { LoadingLine } from "@/components/LoadingLine";
import { getLastOpened } from "@/lib/lastOpened";

/**
 * The main menu's Chat: reopen the conversation last opened on this device,
 * so the same person picks up where they left off. With none (just signed
 * in, a new device, or it was deleted), the start screen ("What would you
 * like to do?"), not the newest conversation: jumping into an old exchange
 * the person did not choose was disorienting. Earlier ones are under
 * History, in the tabs at the top.
 *
 * Straight there, like the Current conversation tab (ChatTopBar). It used to
 * load the whole list first to check the conversation was still there, and
 * the wait showed as "Opening your conversation…" in an empty panel. The
 * check is not needed: deleting one here forgets it (ConversationList), and
 * one deleted on another device says it is no longer available, and is
 * forgotten then (ChatPanel).
 */
export default function ChatIndex() {
  const router = useRouter();

  useEffect(() => {
    const last = getLastOpened();
    const target = last ? `/chat/${last}` : "/chat/new";
    router.replace(target);
    // Never left here: if the app's own page change has not happened after a
    // few seconds (it once stayed on this line for minutes), load the
    // conversation as a whole page instead.
    const fallback = window.setTimeout(() => window.location.replace(target), 3000);
    return () => window.clearTimeout(fallback);
  }, [router]);

  return <LoadingLine className="empty">Opening your conversation…</LoadingLine>;
}
