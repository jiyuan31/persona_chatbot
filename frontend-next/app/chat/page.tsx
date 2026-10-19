"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useConversations } from "@/hooks/useConversations";
import { getLastOpened } from "@/lib/lastOpened";

/**
 * Desktop: jump to the last-opened (or most recent) conversation.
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
    const target = rows.some((c) => c.id === last) ? last : rows[0]?.id;
    router.replace(target ? `/chat/${target}` : "/chat/new");
  }, [list.data, router]);

  return <p className="empty">Choose a conversation on the left, or start a new one.</p>;
}
