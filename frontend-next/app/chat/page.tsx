"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useConversations } from "@/hooks/useConversations";
import { getLastOpened } from "@/lib/lastOpened";

/**
 * Desktop: reopen the conversation last opened on this device, so the same
 * person picks up where they left off. With none (just signed in, a new
 * device, or it was archived or deleted), the start screen ("What would you
 * like to do?"), not the newest conversation: jumping into an old exchange
 * the person did not choose was disorienting, and showed it on screen the
 * moment sign-in finished. The list stays in the sidebar, one tap away.
 * Mobile (<= 768px): this route IS the list screen, so do nothing here.
 */
export default function ChatIndex() {
  const router = useRouter();
  const list = useConversations("active");

  useEffect(() => {
    if (!list.data) return;
    if (!window.matchMedia("(min-width: 769px)").matches) return;
    const rows = list.data.pages.flatMap((p) => p.conversations);
    const last = getLastOpened();
    // Only reopen it if it is still active (it may have been archived or deleted elsewhere).
    const target = last && rows.some((c) => c.id === last) ? last : null;
    router.replace(target ? `/chat/${target}` : "/chat/new");
  }, [list.data, router]);

  return <p className="empty">Choose a conversation on the left, or start a new one.</p>;
}
