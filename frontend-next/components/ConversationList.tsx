"use client";

import { LoadingLine } from "./LoadingLine";
import type { InfiniteData } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useConversations } from "@/hooks/useConversations";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { api } from "@/lib/api";
import { groupByDate } from "@/lib/dates";
import { parseDateSearch } from "@/lib/dateSearch";
import { getLastOpened, setLastOpened } from "@/lib/lastOpened";
import { announceNewConversation } from "@/lib/newConversation";
import { keys } from "@/lib/queryKeys";
import { foundMessage } from "@/lib/search";
import type { ConversationList as ConversationListPage, ConversationSummary } from "@/lib/types";
import { ConversationListItem } from "./ConversationListItem";
import { LinkPending, LinkSpinner } from "./LinkPending";
import { MenuIcon, type MenuIconName } from "./MenuIcons";
import { ReportProblem } from "./ReportProblem";
import { focusSoon, headingNear } from "@/lib/focus";

/** What the assistant keeps, in the Chat section rather than the main menu
    (summaries, the user's own record, are a tab of History). */
const KEPT: { href: string; label: string; icon: MenuIconName; also?: string }[] = [
  { href: "/chat/memories", label: "Memories", icon: "memories" },
];

const MIN_SEARCH_LENGTH = 2;
const SEARCH_DELAY_MS = 300;

/** The Chat section's left column (app/chat/(talk)/layout.tsx): New
    conversation, search, the conversations by date, and the memories and
    summaries kept from them. The main menu is components/AppNav.tsx. */
export function ConversationList({
  selectedId,
  asPage = false,
  top,
}: {
  selectedId?: string;
  asPage?: boolean;
  /** As the History page: its tabs, above the search. */
  top?: React.ReactNode;
}) {
  const qc = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const prefetch = usePrefetchPage();
  // "Find a conversation": the box's text, and the search it starts once
  // typing pauses (from 2 characters; one letter matches nearly everything).
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const text = query.trim();
    const timer = setTimeout(() => setSearch(text.length >= MIN_SEARCH_LENGTH ? text : ""), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [query]);
  const list = useConversations("active", search);
  const [pendingDelete, setPendingDelete] = useState<ConversationSummary | null>(null);
  const deleteReturn = useRef<HTMLElement | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  const rows = list.data?.pages.flatMap((p) => p.conversations) ?? [];
  const groups = groupByDate(rows, (c) => c.last_message_at ?? c.updated_at);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (pendingDelete && !dialog.current?.open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [pendingDelete]);

  const rename = async (id: string, title: string) => {
    await api.updateConversation(id, { title });
    qc.invalidateQueries({ queryKey: keys.lists });
    qc.invalidateQueries({ queryKey: keys.detail(id) });
  };

  // Every cached list, searched or not.
  const removeFromActive = (id: string) =>
    qc.setQueriesData<InfiniteData<ConversationListPage>>({ queryKey: keys.lists }, (data) =>
      data && {
        ...data,
        pages: data.pages.map((p) => ({
          ...p,
          conversations: p.conversations.filter((c) => c.id !== id),
        })),
      },
    );

  // /chat reopens the last-opened conversation; it must not bounce back here.
  const forget = (id: string) => {
    if (getLastOpened() === id) setLastOpened(null);
  };

  const confirmDelete = async () => {
    const c = pendingDelete;
    if (!c) return;
    setPendingDelete(null);
    setActionError(null);
    removeFromActive(c.id);
    forget(c.id);
    try {
      await api.deleteConversation(c.id);
    } catch {
      setActionError("We could not delete this conversation. Please try again.");
      return;
    } finally {
      qc.removeQueries({ queryKey: keys.detail(c.id) });
      qc.invalidateQueries({ queryKey: keys.lists });
    }
    // The day's heading, or (its last conversation gone) the first one left.
    focusSoon(
      deleteReturn.current,
      document.querySelector<HTMLElement>(".conversation-group-heading"),
    );
    if (c.id === selectedId) router.push("/chat");
  };

  return (
    <section
      className={asPage ? "conversation-history" : "sidebar conversation-column"}
      aria-labelledby={asPage ? undefined : "conversations-title"}
      aria-label={asPage ? "Your conversations" : undefined}
    >
      {asPage && top}
      {/* As the History page, the Chat tabs have New conversation and Memories. */}
      {!asPage && (
      <div className="sidebar-header">
        <div className="sidebar-title-row">
          <h1 id="conversations-title">Conversations</h1>
        </div>
        <Link
          className="btn btn-primary"
          href="/chat/new"
          // Already on /chat/new, the page starts afresh (lib/newConversation.ts).
          onClick={announceNewConversation}
          style={{ display: "grid", placeItems: "center", textDecoration: "none" }}
        >
          <LinkPending whilePending="Opening…">New conversation</LinkPending>
        </Link>
        <ul className="chat-kept-links">
          {KEPT.map((item) => (
            <li key={item.href}>
              <Link
                className="btn btn-with-icon"
                href={item.href}
                {...prefetch(item.href)}
                aria-current={pathname === item.href || pathname === item.also ? "page" : undefined}
              >
                <LinkPending whilePending={<LinkSpinner />}>
                  <MenuIcon name={item.icon} />
                </LinkPending>
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      </div>
      )}

      {actionError && (
        <p className="notice error" role="alert">
          {actionError} <ReportProblem area="conversations" />
        </p>
      )}

      {list.isPending && <LoadingLine className="sidebar-note">Loading conversations…</LoadingLine>}
      {list.isError && (
        <p className="notice error" role="alert">
          We could not load your conversations.{" "}
          <button className="btn-link" onClick={() => list.refetch()}>
            Try again
          </button>{" "}
          <ReportProblem area="conversations" />
        </p>
      )}
      <div className="conversation-search" role="search">
        <label htmlFor="conversation-search">Find a conversation</label>
        <div className="conversation-search-row">
          <input
            id="conversation-search"
            className="text-input"
            type="search"
            value={query}
            maxLength={100}
            placeholder="Word or date, e.g. 3 November"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQuery("")}
          />
          {query && (
            <button type="button" className="btn" onClick={() => setQuery("")}>
              Clear
            </button>
          )}
        </div>
      </div>

      {list.isSuccess && rows.length === 0 && (
        <p className="sidebar-note" role="status">
          {!search
            ? "No conversations yet. Start a new one!"
            : parseDateSearch(search)
              ? `No conversations from “${search}”.`
              : `No conversations with “${search}”.`}
        </p>
      )}
      {search && rows.length > 0 && (
        <p className="sr-only" role="status">
          {foundMessage(rows.length, "conversation", "conversations")}
        </p>
      )}

      <div className="conversation-list">
        {groups.map((group) => (
          <section key={group.label} aria-labelledby={`group-${group.label}`}>
            <h2 className="conversation-group-heading" id={`group-${group.label}`}>
              {group.label}
            </h2>
            <ul className="conversation-group">
              {group.items.map((c) => (
                <ConversationListItem
                  key={c.id}
                  conversation={c}
                  selected={c.id === selectedId}
                  onRename={rename}
                  onDelete={(c) => {
                    // Its ⋯ button goes with the row: to the day's heading.
                    deleteReturn.current = headingNear(document.activeElement);
                    setPendingDelete(c);
                  }}
                />
              ))}
            </ul>
          </section>
        ))}
        {list.hasNextPage && (
          <div>
            <button
              className="btn"
              style={{ width: "100%" }}
              disabled={list.isFetchingNextPage}
              onClick={() => list.fetchNextPage()}
            >
              {list.isFetchingNextPage ? "Loading…" : search ? "Show more results" : "Show older conversations"}
            </button>
          </div>
        )}
      </div>

      <dialog ref={dialog} aria-labelledby="delete-title" onClose={() => setPendingDelete(null)}>
        <h2 id="delete-title">Delete this conversation?</h2>
        <p>
          This cannot be undone. Your memories and the summaries you kept of it stay.
        </p>
        <div className="actions">
          <button className="btn" onClick={() => setPendingDelete(null)} autoFocus>
            Cancel
          </button>
          <button className="btn btn-danger" onClick={confirmDelete}>
            Delete
          </button>
        </div>
      </dialog>
    </section>
  );
}
