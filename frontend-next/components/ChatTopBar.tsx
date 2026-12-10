"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { LinkPending, LinkSpinner } from "@/components/LinkPending";
import { MenuIcon } from "@/components/MenuIcons";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { getLastOpened } from "@/lib/lastOpened";
import { HISTORY_HREF, MEMORIES_HREF, SUMMARIES_HREF } from "./HistoryTabs";
import { announceNewConversation } from "@/lib/newConversation";

export { HISTORY_HREF };

/** A conversation's own page (/chat/<id>), not the start screen or History. */
export function isOpenConversationPath(pathname: string): boolean {
  return /^\/chat\/[0-9a-f-]{36}$/i.test(pathname);
}

/**
 * Across the top of every Chat page (app/chat/(talk)/layout.tsx): one band of
 * tabs, Current conversation · History · Memories, underlined where you
 * are, and New conversation at the end, the one filled button.
 *
 * It was a row of three buttons over a title bar, and on History and Saved
 * memories the title bar repeated the highlighted button's name. Now the
 * underline says where you are, so no page names itself twice, and the band
 * is the same on every Chat page.
 *
 * "Current conversation" is the one you are in, or else the one you were last
 * in on this device (straight to it: through /chat it waited for the whole
 * list first, and deleting it here forgets it, ConversationList). It
 * keeps one name, not the conversation's title: a long title was cut off
 * mid-word, and a tab that changed width moved History and Memories
 * along with it. The title is at the top of the conversation instead
 * (ChatPanel). Before the first conversation there is nothing to go back to,
 * so the tab is left out.
 */
export function ChatTopBar() {
  const pathname = usePathname();
  const prefetch = usePrefetchPage();
  const inConversation = isOpenConversationPath(pathname);
  // Read after mounting (storage is not there on the server), and again on
  // every page: opening a conversation sets it (ChatPanel).
  const [lastId, setLastId] = useState<string | null>(null);
  useEffect(() => setLastId(getLastOpened()), [pathname]);
  const current = (href: string, also: string[] = []) =>
    pathname === href || also.includes(pathname) ? "page" : undefined;

  return (
    <nav className="chat-topbar" aria-label="Chat">
      <div className="chat-tabs">
        {(inConversation || lastId) && (
          <Link
            className="chat-tab"
            href={inConversation ? pathname : `/chat/${lastId}`}
            aria-current={inConversation ? "page" : undefined}
            aria-label="Current conversation"
          >
            <MenuIcon name="assistant" />
            <span className="topbar-long">Current conversation</span>
            <span className="topbar-short" aria-hidden="true">
              Current
            </span>
          </Link>
        )}
        <Link className="chat-tab" href={HISTORY_HREF} {...prefetch(HISTORY_HREF)} aria-current={current(HISTORY_HREF, [SUMMARIES_HREF])}>
          <LinkPending whilePending={<LinkSpinner />}>
            <MenuIcon name="history" />
          </LinkPending>
          <span>History</span>
        </Link>
        <Link
          className="chat-tab"
          href={MEMORIES_HREF}
          {...prefetch(MEMORIES_HREF)}
          aria-current={current(MEMORIES_HREF)}
          aria-label="Memories"
        >
          <LinkPending whilePending={<LinkSpinner />}>
            <MenuIcon name="memories" />
          </LinkPending>
          <span>Memories</span>
        </Link>
      </div>
      <Link
        className="btn btn-primary btn-with-icon chat-new"
        href="/chat/new"
        // Already on /chat/new, the page starts afresh (lib/newConversation.ts).
        onClick={announceNewConversation}
        aria-current={current("/chat/new")}
        aria-label="New conversation"
      >
        <LinkPending whilePending={<LinkSpinner />}>
          <MenuIcon name="plus" />
        </LinkPending>
        <span className="topbar-long">New conversation</span>
      </Link>
    </nav>
  );
}
